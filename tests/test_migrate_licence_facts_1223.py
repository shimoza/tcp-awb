"""The licence and end-of-support answers of `awb migrate` come from the knowledge base by fact id when it runs
(awb/tcp/licences.py, awb/tcp/rvtools.py). A small invented knowledge base: the facts of the sample and those below."""
from __future__ import annotations

from datetime import date

import pytest

from awb.tcp import licences, migrate, rvtools
from tests import rvtools_sample as sample
from tests.test_migrate_vmware import lines_of, mig, read  # noqa: F401 (fixture)
from tests.test_review import project  # noqa: F401 (fixture)

TODAY = date(2026, 12, 23)
NEW = {
    "KB-RI5H": "Customers with subscription licences or licences with active Software Assurance run the software, Windows "
               "Server and SQL Server among it, on shared servers of an Authorized Outsourcer. The service description is "
               "narrower: it limits own licences to Physical and Dedicated Hosts.",
    "KB-QEZP": "Licensed copies may be used on devices managed by an Authorized Outsourcer when all these devices are and "
               "stay fully dedicated to the customer. This clause asks for no Software Assurance.",
    "KB-6F4P": "No public source was found that says that TCP is an Authorized Outsourcer: ask for a written statement.",
    "KB-ABTB": "By server: all physical cores of the licensed server, at least 8 per processor and 16 per server. By virtual "
               "machine: its virtual cores, at least 8 per machine, open to subscription licences or active Software "
               "Assurance only.",
    "KB-QJB3": "By server: all physical cores, at least four per processor. By virtual machine: its virtual cores, at least "
               "four per machine, open to subscription licences or active Software Assurance only.",
    "KB-72QA": "RDS for SQL Server runs under the License Included model only and does not support bring your own license "
               "(BYOL). Here the Standard rows add nothing to the instance rate, the Enterprise rows are charged on top.",
    "KB-FHJT": "A customer deploys his own subscriptions under the Cloud Access programme. Conditions: enough units are "
               "bought, the units are not based on physical attributes alone and the cloud vendor is authorized by Red Hat "
               "for Cloud Access.",
    "KB-RC36": "The entry does not say whether TCP takes part in Cloud Access.",
    "KB-TLOJ": "Own subscriptions run in public clouds that SUSE has certified and lists on its public cloud page. The "
               "customer first registers the subscription in the SUSE Customer Center.",
    "KB-NUMG": "The public cloud page of SUSE does not name T Cloud Public (TCP).",
    "KB-TIGS": "With BYOL the customer does not pay for the OS licence. Neither the user guide nor the service description "
               "says which price row such an ECS takes.",
    "KB-IV4U": "A Linux ECS set to BYOL gets no internal update repositories of the platform: the customer provides and "
               "configures working update repositories himself.",
    "KB-OBB6": "T Cloud Public (TCP) is not named among the Authorized Cloud Environments.",
    "KB-2V3G": "By the Processor metric count all processors where the programs are installed or running, the cores multiplied "
               "by the core factor. In it current Intel Xeon and AMD EPYC processors have the factor 0.5.",
    "KB-YGDP": "There is no Oracle document gives a vCPU count for a shared ECS or for part of a Dedicated Host.",
    "KB-SCPY": "For the service one Oracle Database Enterprise Edition licence is needed for every 4 vCPUs.",
    "KB-72OS": "End of extended support at Microsoft: Windows Server 2008 R2 on 2020-01-14, 2012 and 2012 R2 on 2023-10-10, "
               "2016 on 2027-01-12, 2019 on 2029-01-09, 2022 on 2031-10-14. Extended Security Updates (ESU) for 2012 and "
               "2012 R2 ended on 2026-10-13.",
    "KB-5MET": "End of extended support of SQL Server at Microsoft: 2016 on 2026-07-14, 2017 on 2027-10-12, 2019 on "
               "2030-01-08.",
    "KB-XKLJ": "End of maintenance support: RHEL 7 on 2024-06-30, RHEL 8 on 2029-05-31, RHEL 9 on 2032-05-31.",
    "KB-P2TE": "General support of SLES 11 ended on 2019-03-31 and of SLES 12 (SP5) on 2024-10-31, SLES 15 (SP7) has it "
               "until 2031-07-31 and SLES 16 until 2035-11-30. SP6 and all earlier service packs of SLES 15 are past "
               "general support (SP6 since 2025-12-31).",
    "KB-HBSU": "End of standard security maintenance: 20.04 in May 2025, 22.04 in May 2027, 24.04 in May 2029.",
    "KB-2JJ6": "End of life and end of long term support (LTS): Debian 11 on 2024-08-14 and 2026-08-31, Debian 12 on "
               "2026-07-11 and 2028-06-30, Debian 13 on 2028-08-09 and 2030-06-30.",
    "KB-EFYB": "End of Premier Support and of Extended Support: Oracle Linux 6 in March 2021 and December 2024, 7 in "
               "December 2024 and July 2029, 8 in July 2029 and July 2032.",
}


def base(changed: dict | None = None):
    return sample.facts({i: sample.entry(i, text) for i, text in NEW.items()} | (changed or {}))


def licences_text(mig, changed: dict | None = None) -> str:  # noqa: F811
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    return migrate.write_licences(mig, base(changed))


def questions(text: str) -> list[str]:
    return [x[2:] for x in text.split("## Questions")[1].splitlines() if x.startswith("- ")]


def section(text: str, name: str) -> str:
    return text.split("## %s (" % name)[1].split("\n## ")[0]


def test_a_rule_of_a_vendor_is_shown_as_his_rule_with_its_fact(mig):  # noqa: F811
    text = licences_text(mig)
    for name, vendor, ids in (("Windows Server", "Microsoft", ("RI5H", "QEZP", "ABTB")),
                              ("SQL Server", "Microsoft", ("RI5H", "QEZP", "QJB3")),
                              ("Red Hat Enterprise Linux", "Red Hat", ("FHJT",)),
                              ("SUSE Linux Enterprise", "SUSE", ("TLOJ",)), ("Oracle Database", "Oracle", ("OBB6, KB-2V3G",))):
        rules = [x for x in section(text, name).splitlines() if "%s's terms say" % vendor in x]
        assert len(rules) == len(ids), name
        for line, i in zip(rules, ids):
            assert line.endswith("your own agreement decides [KB-%s]" % i), line
    assert "[KB-72QA]" in section(text, "SQL Server") and "[KB-SCPY]" in section(text, "Oracle Database")
    assert "[KB-IV4U]" in section(text, "Oracle Linux")
    assert "shared ECS: open, no Oracle document gives a count" in section(text, "Oracle Database")


def test_only_what_nobody_wrote_down_is_asked_and_never_an_edition_the_customer_named(mig):  # noqa: F811
    """Replaces test_only_what_nobody_wrote_down_is_asked_of_the_right_one_and_once (2026-12-24: the software of R-12
    names the Enterprise edition, so the question for it is gone; all the rest is as before)."""
    asked = questions(licences_text(mig))
    assert [q.split(":")[0] for q in asked] == ["Customer", "Telekom", "Microsoft", "Red Hat or Telekom", "SUSE", "Oracle",
                                               "Oracle", "Customer", "Telekom", "Telekom"]
    outsourcer = [q for q in asked if "Authorized Outsourcer" in q]
    assert len(outsourcer) == 1 and outsourcer[0].endswith("[KB-6F4P] (R-2, R-3, R-5)")
    assert not any(q.startswith(("Microsoft: which own", "Red Hat: do the terms", "SUSE: do the terms")) for q in asked)
    assert any("price row" in q and "[KB-TIGS]" in q for q in asked)
    assert len(set(asked)) == len(asked)


GONE = {"missing": None,
        "retired": sample.entry("KB-QEZP", NEW["KB-QEZP"], retired="2026-12-24", why="wrong"),
        "expired": sample.entry("KB-QEZP", NEW["KB-QEZP"], expires="2026-01-01"),
        "changed": sample.entry("KB-QEZP", "The clause was withdrawn.")}


@pytest.mark.parametrize("how", GONE)
def test_a_fact_that_does_not_stand_is_named_and_its_question_comes_back(mig, how):  # noqa: F811
    text = licences_text(mig, {"KB-QEZP": GONE[how]})
    assert "open, no fact carries it (KB-QEZP is %s)" % how in section(text, "Windows Server")
    asked = questions(text)
    assert any(q.startswith("Microsoft: which own licences may run on a dedicated host") for q in asked)
    assert not any("Authorized Outsourcer" in q for q in asked), "a rest of an answer that is gone"


def test_a_merged_fact_answers_through_its_successor(mig):  # noqa: F811
    text = licences_text(mig, {"KB-QEZP": sample.entry("KB-QEZP", retired="2026-12-24", why="merged into KB-ABCD"),
                               "KB-ABCD": sample.entry("KB-ABCD", NEW["KB-QEZP"])})
    assert "your own agreement decides [KB-ABCD]" in text and "KB-QEZP" not in text


def test_an_expired_rule_of_the_platform_is_open_too(mig):  # noqa: F811
    text = licences_text(mig, {"KB-SOBG": sample.entry("KB-SOBG", expires="2026-01-01"), "KB-6EWX": None})
    assert "shared ECS: open, no fact carries it (KB-SOBG is expired)" in section(text, "Windows Server")
    assert "| R-3 | Windows Server, SQL Server | %s | open |" % sample.SA in text
    assert any(q.startswith("Telekom: which Windows Server versions") for q in questions(text))


def test_no_rule_is_told_without_any_fact(mig):  # noqa: F811
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    text = migrate.write_licences(mig, sample.facts(dict.fromkeys(sample.FACTS)))
    for line in text.split("## Machines")[0].splitlines():
        if line.startswith("- "):
            assert ": open, no fact carries it" in line, line
    assert "terms say" not in text and "Enterprise Edition only" not in text and "dedicated host only" not in text


# --------------------------------------------------------------------------- end of support


def support(os_: str = "", software: str = "", changed: dict | None = None) -> dict:
    row = {"row": "R-1", "source": "vmware", "os": os_, "software": software, "power": "", "template": False,
           "placeholder": False, "disks": [], "firmware": "", "secure_boot": False, "snapshots": 0, "usb": 0,
           "passthrough": False}
    found = [o for o in rvtools.obstacles({"rows": [row]}, base(changed), TODAY) if o["what"] == "end of support"]
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("os_, software, state, when, fact", [
    ("Microsoft Windows Server 2012 R2 (64-bit)", "", "past", "2023-10-10", "KB-72OS"),
    ("Microsoft Windows Server 2012 (64-bit)", "", "past", "2023-10-10", "KB-72OS"),
    ("Microsoft Windows Server 2016 (64-bit)", "", "within 12 months", "2027-01-12", "KB-72OS"),
    ("Microsoft Windows Server 2022 (64-bit)", "", "later", "2031-10-14", "KB-72OS"),
    ("", "SQL Server 2016 Standard", "past", "2026-07-14", "KB-5MET"),
    ("", "MS SQL Server 2019", "later", "2030-01-08", "KB-5MET"),
    ("Red Hat Enterprise Linux 7.9 (64-bit)", "", "past", "2024-06-30", "KB-XKLJ"),
    ("Red Hat Enterprise Linux 9 (64-bit)", "", "later", "2032-05-31", "KB-XKLJ"),
    ("SUSE Linux Enterprise 12 (64-bit)", "", "past", "2024-10-31", "KB-P2TE"),
    ("SUSE Linux Enterprise Server 12 SP4", "", "past", "the newest, SP5, had it until 2024-10-31", "KB-P2TE"),
    ("SUSE Linux Enterprise Server 15 SP7", "", "later", "2031-07-31", "KB-P2TE"),
    ("SUSE Linux Enterprise Server 15 SP5", "", "past", "before SP7", "KB-P2TE"),
    ("Ubuntu 22.04 LTS", "", "within 12 months", "May 2027", "KB-HBSU"),
    ("Debian GNU/Linux 12 (64-bit)", "", "past", "2026-07-11, long term support until 2028-06-30", "KB-2JJ6"),
    ("Oracle Linux 7 (64-bit)", "", "past", "December 2024, Extended Support until July 2029", "KB-EFYB"),
    ("Oracle Linux 8 (64-bit)", "", "later", "July 2029, Extended Support until July 2032", "KB-EFYB")])
def test_the_end_of_support_of_a_version_comes_with_its_date(os_, software, state, when, fact):
    got = support(os_, software)
    assert got["reason"].startswith(state + ": ") and when in got["reason"] and "(R-1)" in got["reason"], got
    assert got["facts"] == fact and got["row"] == rvtools.ALL
    assert got["kind"] == {"past": "prepare", "within 12 months": "check", "later": "no obstacle"}[state]


@pytest.mark.parametrize("os_, software", [
    ("Ubuntu Linux (64-bit)", ""), ("Microsoft Windows Server 2016 or later (64-bit)", ""),
    ("Microsoft Windows Server 2008 (64-bit)", ""), ("Microsoft Windows 10 (64-bit)", ""),
    ("Red Hat Enterprise Linux 4/5 (64-bit)", ""), ("Oracle Linux 4/5/6 (64-bit)", ""), ("Debian (64-bit)", ""),
    ("SUSE Linux Enterprise 15 (64-bit)", ""), ("SUSE Linux Enterprise Server for SAP 15 SP7", ""),
    ("Ubuntu 23.10", ""), ("CentOS 7 (64-bit)", ""), ("", "SQL Server"), ("", "SQL Server 2008 R2"),
    ("", "Oracle Database 19c")])
def test_a_version_nobody_knows_stays_a_check(os_, software):
    got = support(os_, software)
    assert got["kind"] == "check" and got["reason"].startswith("check: "), got


@pytest.mark.parametrize("entry, why", [
    (None, "missing"), (sample.entry("KB-XKLJ", NEW["KB-XKLJ"], expires="2026-01-01"), "expired"),
    (sample.entry("KB-XKLJ", "Read the page of the vendor."), "changed")])
def test_an_end_of_support_whose_fact_does_not_stand_is_a_check(entry, why):
    got = support("Red Hat Enterprise Linux 9 (64-bit)", changed={"KB-XKLJ": entry})
    assert got["kind"] == "check" and "2032" not in got["reason"]
    assert why == "changed" or "KB-XKLJ is %s" % why in got["reason"]


@pytest.mark.parametrize("today, state", [(date(2031, 5, 30), "later"), (date(2031, 5, 31), "within 12 months"),
                                          (date(2032, 5, 31), "within 12 months"), (date(2032, 6, 1), "past")])
def test_the_edges_of_the_twelve_months(mig, today, state):  # noqa: F811
    inv = read(mig, sample.write_copy(mig / "input" / "copy.md"))
    inv["rows"] = inv["rows"][:1]
    got = [o["reason"] for o in rvtools.obstacles(inv, base(), today) if o["what"] == "end of support"]
    assert len(got) == 1 and got[0].startswith(state + ": ")


def test_the_boot_test_that_expired_stays_marked(mig):  # noqa: F811
    inv = read(mig, sample.write_copy(mig / "input" / "copy.md"))
    old = {i: sample.entry(i, expires="2026-12-13") for i in ("KB-GZPY", "KB-ZGOO")}
    line = next(o for o in lines_of(inv, base(old))["R-5"] if o["what"] == "operating system and flavor")
    assert line["facts"] == "KB-GZPY (expired, check again), KB-ZGOO (expired, check again)"
