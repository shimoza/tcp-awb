"""Findings C-01, C-12, C-17, C-18, C-19, C-37, C-38, C-39 and C-40 of the correctness review of 2026-11-28: names
that passed the wipe of an import or a copy the final check deleted, and two over-scrubs of SQL Server words.

Every fix has its counter test: the technical words of the finding (a SQL Server instance, an app pool, a service
login, a hyphen compound) stay as written. The names are invented (tests/fixtures.py).
"""
from __future__ import annotations

import io
import re
from email.message import EmailMessage

import pytest

from awb import intake
from awb.extract import office
from awb.extract import text as extract_text
from awb.intake.engine import _Engine
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

SHORT_FORM = fx.CUSTOMER_FORMS[1]          # a registered short form of the customer
PERSON = fx.PLANTED_PERSON                 # an unregistered person
SURNAME = PERSON.split()[1]


def _run(home, name: str, data: bytes):
    """Import one file: the copy (or None) and the private report."""
    path = home.inbox / name
    path.write_bytes(data)
    res = intake.run([path], "new", home)
    private = res.private_report.read_text(encoding="utf-8") if res.private_report else ""
    out = res.outputs[0].read_bytes().decode("utf-8") if res.outputs else None
    return out, private


def _collect(*texts: str) -> list[list[str]]:
    """Learn every text like one import run, then wipe each: the wiped values of each text."""
    state = rs.WipeState()
    for t in texts:
        rs.learn(state, t, [], [])
    return [[t[w.start:w.end] for w in rs.collect(t, [], state)] for t in texts]


def _wipe(text: str) -> str:
    engine = _Engine([], entry=True)
    engine.detect("F-TEST detect", text)
    return engine.sanitize(text, "F-TEST output")[0]


# --------------------------------------------------------------------------- C-01: code outside the literals


@pytest.mark.parametrize("name,src", [
    ("a.sh", "echo Angebot fuer %s fertig\n"),
    ("a.ps1", "Write-Host Angebot fuer %s fertig\n"),
    ("a.sql", "EXEC %s.dbo.sp_run;\n"),
    ("a.bat", "net use Z: \\\\fs01\\%s\n"),
])
def test_a_registered_form_after_an_escaped_quote_or_as_a_bare_word_becomes_its_code(home, name, src):
    out, _ = _run(home, name, (src % SHORT_FORM).encode("utf-8"))
    assert out is not None
    assert SHORT_FORM not in out
    assert fx.CUSTOMER_CODE in out


@pytest.mark.parametrize("name,src", [
    ("b.sh", 'echo \\"start\\"\necho "Kontakt ist Herr %s heute"\n'),
    ("b.ps1", 'Write-Host `"start`"\n$x = "Kontakt ist Herr %s heute"\n'),
    ("b.sql", "INSERT INTO t VALUES (1, 'it\\'s ok', 'Kontakt: Herr %s prueft das Angebot');\n"),
])
def test_an_escaped_quote_outside_a_string_no_longer_flips_literal_and_code(home, name, src):
    out, _ = _run(home, name, (src % PERSON).encode("utf-8"))
    assert out is not None and SURNAME not in out
    assert "[person 1]" in out


def test_escaped_quotes_a_sql_path_and_the_code_around_them_stay_as_written(home):
    src = ("SELECT 'C:\\', name FROM SQLSRV01.master.dbo.sysdatabases;\n"
           "BACKUP DATABASE crm TO DISK = 'D:\\Backup\\' WITH NOINIT;\n")
    assert extract_text.code_segments(src, "sql")[1][:2] == (7, 12)
    out, _ = _run(home, "c.sql", src.encode("utf-8"))
    assert out is not None and src.strip("\n") in out
    sh = 'echo \\"start\\" && grep -E "^x" /etc/hosts\nWrite-Host done\n'
    out, _ = _run(home, "c.sh", sh.encode("utf-8"))
    assert out is not None and sh.strip("\n") in out


# --------------------------------------------------------------------------- C-12: CRLF code files


def test_a_crlf_powershell_file_with_a_learned_word_in_an_identifier_arrives(home):
    src = ("# Kontakt: Frau %s prueft das Skript\r\n$%s_count = 1\r\nWrite-Host $%s_count\r\n"
           % (PERSON, SURNAME, SURNAME))
    out, private = _run(home, "count.ps1", src.encode("utf-8"))
    assert out is not None, [line for line in private.splitlines() if "final check" in line]
    assert PERSON not in out
    assert "# Kontakt: Frau [person 1] prueft das Skript\r\n$%s_count = 1\r\n" % SURNAME in out, \
        "the line ends stay CRLF and the code stays as written"


# --------------------------------------------------------------------------- C-17: language per part


def test_a_german_mail_with_an_english_attachment_passes_its_final_check(home):
    run_words = " ".join(fx.MEETING_LASTS[2:4])      # a capitalised run with no first name of the list
    de = ("Hallo zusammen, wir haben die Unterlagen für das Projekt geprüft und die Ergebnisse sind gut. "
          "Auch die Abteilung %s hat die Planung der Migration mit dem Team und der IT besprochen. Es ist nicht klar, "
          "ob wir das bis Freitag schaffen, aber wir sind auf einem guten Weg und es gibt noch Zeit für die Tests."
          % run_words)
    en = " ".join(["The migration plan covers the network, the storage and the compute layer of the platform "
                   "and it is ready for review by the team."] * 8) + "\n"
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "a@example.org", "b@example.org", "Stand"
    m.set_content(de)
    m.add_attachment(en.encode("utf-8"), maintype="text", subtype="plain", filename="plan.txt")
    out, private = _run(home, "stand.eml", bytes(m))
    assert out is not None, [line for line in private.splitlines() if "final check" in line]
    assert "The migration plan covers the network" in out


def test_an_english_part_is_still_read_as_english_by_the_final_check():
    engine = _Engine([], entry=True)
    text = ("# F-ABCD\n\n- file id: F-ABCD\n- kind: eml\n- state: ok\n- notes: none\n\nShort note.\n\n"
            "## F-ABCD.1\n\n- file id: F-ABCD.1\n- kind: text\n- state: ok\n- notes: none\n\n"
            "The owner of the plan is %s and the review is done.\n" % PERSON)
    assert len(intake._body_hits(engine, text)) == 1, "the person of the English part is found"


# --------------------------------------------------------------------------- C-18: strong rules over technical words


def test_a_short_surname_in_capitals_after_a_title_and_a_hyphenated_account_are_wiped():
    caps = fx.MEETING_LASTS[1].upper()
    texts = ("Heute erteilt Frau %s die Freigabe.\n" % caps,
             "Wir legen den Code unter github.com/%s-dev/infra ab.\n" % fx.CODE_HOST_ACCOUNT,
             "Dann ssh %s-ops@build01 und neu starten.\n" % fx.MEETING_LASTS[0].lower())
    assert _collect(*texts) == [[caps], [fx.CODE_HOST_ACCOUNT + "-dev"], [fx.MEETING_LASTS[0].lower() + "-ops"]]


def test_service_logins_public_accounts_and_hyphen_terms_after_a_title_stay():
    texts = ("Dann ssh ec2-user@web-01, sudo -u app-svc, ssh backup-agent@build01 und ssh root@db-01.\n",
             "Login als svc-backup@build01 und deploy-bot@ci01 per ssh.\n",
             "Siehe github.com/hashicorp/terraform-provider-aws und github.com/terraform-aws-modules/vpc.\n",
             "Herr IT-Leiter und die Frau VPN-Admin prüfen den load-balancer.\n")
    assert _collect(*texts) == [[], [], [], []]


# --------------------------------------------------------------------------- C-19: anchors of tracked changes


def _docx(paragraph: list[tuple[str, str]]) -> bytes:
    """A word file of one paragraph: (kind, text) pieces; kind is run, ins, del, ins-del (a deletion inside an
    insertion), moveFrom or moveTo."""
    import docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    def change(tag: str, text: str, deleted: bool, number: int):
        el = OxmlElement(tag)
        el.set(qn("w:id"), str(number))
        el.set(qn("w:author"), "reviewer %d" % number)
        r = OxmlElement("w:r")
        t = OxmlElement("w:delText" if deleted else "w:t")
        t.text = text
        r.append(t)
        el.append(r)
        return el

    d = docx.Document()
    p = d.add_paragraph()
    for i, (kind, text) in enumerate(paragraph, 1):
        if kind == "run":
            p.add_run(text)
        elif kind == "ins-del":
            head, tail = text.split("|")
            el = change("w:ins", head, False, i)
            el.append(change("w:del", tail, True, i + 10))
            p._p.append(el)
        else:
            p._p.append(change("w:" + kind, text, kind in ("del", "moveFrom"), i))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _changes(data: bytes) -> list[tuple[str, str, str]]:
    import zipfile
    from xml.etree import ElementTree as ET
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))
    return [(kind, text, anchor) for kind, _, text, anchor in office._tracked_changes(root)]


def test_an_anchor_never_starts_inside_a_word():
    before = "zuständig beim Kunden ist Herr %s, er hat das Angebot heute geprüft und " % SURNAME
    assert before[-40 - 1].isalpha() and before[-40].isalpha(), "the 40-character cut lands inside the surname"
    (kind, text, anchor), = _changes(_docx([("run", before), ("ins", "freigegeben")]))
    assert (kind, text) == ("insertion", "freigegeben")
    assert before.endswith(anchor) and anchor.startswith("er hat das Angebot")
    assert not any(SURNAME[i:] in anchor for i in range(1, len(SURNAME) - 1))


def test_an_anchor_that_starts_on_a_word_boundary_keeps_its_forty_characters():
    before = "Lieferung: " + "planned for the week of the first offer "
    assert before[-41] == " " and len(before[-40:]) == 40
    (_, _, anchor), = _changes(_docx([("run", before), ("ins", "and the second")]))
    assert anchor == before[-40:]


def test_a_deletion_inside_an_insertion_and_a_move_are_listed():
    changes = _changes(_docx([("run", "Geplant ist die Lieferung "), ("ins-del", "für Montag|und Dienstag"),
                              ("run", " wie vereinbart, "), ("moveFrom", "per Post"), ("moveTo", "per Kurier"),
                              ("run", " zum Lager.")]))
    assert [(k, t) for k, t, _ in changes] == [("insertion", "für Montag"), ("deletion", "und Dienstag"),
                                               ("moved away", "per Post"), ("moved here", "per Kurier")]
    assert changes[1][2].endswith("Lieferung für Montag")
    assert changes[3][2].endswith("wie vereinbart, "), "the source of a move is no part of the anchor"


# --------------------------------------------------------------------------- C-37: a guarded surname before a dot


def test_frau_klein_at_the_end_of_a_sentence_still_goes():
    word = fx.WORD_SURNAME
    assert _collect("Frau %s hat das Angebot geprüft.\n" % word, "Wir warten auf %s.\n" % word) == [[word], [word]]


def test_an_adjective_before_a_dot_and_an_abbreviation_stay():
    word = fx.WORD_SURNAME
    assert _collect("Frau %s hat das Angebot geprüft.\n" % word,
                    "Wert ist zu %s. Es bleibt die Max. Output TPM und die Min. Laufzeit.\n" % word.lower()) == [[word], []]


# --------------------------------------------------------------------------- C-38: a short learned form after \n


def test_a_short_learned_surname_after_a_written_line_break_is_wiped():
    short = fx.MEETING_LASTS[1]
    found = _collect("Frau %s hat das Angebot geprüft.\n" % short,
                     '{"note": "erste Zeile\\n%s kommt morgen"}\n' % short,
                     "DESCRIPTION:Termin\\n%s kommt\\tum zehn\n" % short)
    assert found == [[short], [short], [short]]


def test_a_short_learned_surname_inside_a_word_stays():
    short = fx.MEETING_LASTS[1]
    found = _collect("Frau %s hat das Angebot geprüft.\n" % short,
                     "Es bleiben die Werte a%sx und %sq, \\x%s auch.\n" % (short.lower(), short.lower(), short.lower()))
    assert found == [[short], []]


# --------------------------------------------------------------------------- C-39: SQL Server instance, app pool


def test_a_sql_instance_name_and_an_app_pool_stay():
    text = ("Connect to SQLSRV01\\SQLEXPRESS and run the job.\n"
            "The pool IIS APPPOOL\\DefaultAppPool needs read rights.\n"
            "Instance SQLSRV01\\MSSQLSERVER, service NT SERVICE\\MSSQLSERVER and NT AUTHORITY\\SYSTEM.\n"
            "Server=DBHOST02\\SALESDB;Database=crm\n")
    engine = _Engine([], entry=True)
    engine.detect("F-TEST detect", text)
    assert engine.sanitize(text, "F-TEST output")[0] == text
    assert engine.learned_forms() == [], "no instance name is learned as a person form"


def test_a_windows_account_in_login_context_still_goes():
    for line in ("CREATE LOGIN [%s\\%s] FROM WINDOWS;\n", "runas /user:%s\\%s cmd\n",
                 "Benutzer %s\\%s hat keinen Zugriff.\n", "The account %s\\%s is locked.\n"):
        out = _wipe(line % (fx.LOGIN_DOMAIN, fx.LOGIN_SHORT))
        assert fx.LOGIN_SHORT not in out, line


# --------------------------------------------------------------------------- C-40: a lone first name after a slash


def test_a_first_name_after_a_slash_is_wiped():
    first = fx.HOST_FIRST
    assert _collect("Bitte bis morgen an support/%s schicken.\n" % first) == [[first]]
    assert _collect("Bitte den Bericht an team/%s weiterleiten.\n" % fx.MEETING_FIRSTS[3]) == [[fx.MEETING_FIRSTS[3]]]


def test_a_pair_of_words_with_a_slash_stays():
    assert _collect("Bitte die Min/Max-Werte und Min/Max prüfen, dann QwenVL-Max und Ein/Aus.\n") == [[]]


# --------------------------------------------------------------------------- R-1 to R-4: the second review


@pytest.mark.parametrize("line", [
    "D:\\Share\\data %s\\%s:(OI)(CI)(M)\n",
    "Mitglieder:\n%s\\%s\n",
    "%s\\%s;finance;2024-01-03\n",
    "Access : %s\\%s Allow FullControl\n",
    "Geaendert von %s\\%s am 03.01.\n",
    "%s\\%s hat das Ticket eroeffnet.\n",
])
def test_r1_a_windows_account_with_no_login_word_on_its_line_is_still_wiped(line):
    """R-1 of the review of the fixes (C-39 turned round): DOMAIN\\login is an account by default; only a SQL
    Server instance, a built-in identity or a tech term stays (test_a_sql_instance_name_and_an_app_pool_stay)."""
    out = _wipe(line % (fx.LOGIN_DOMAIN, fx.LOGIN_SHORT))
    assert fx.LOGIN_SHORT not in out, out


@pytest.mark.parametrize("src", [
    "SELECT * FROM t WHERE pfad = 'C:\\' AND kontakt = %s;\n",
    "SET @p = 'D:\\Backup\\' + @name;\nINSERT INTO k VALUES (1, %s);\n",
    "SELECT 'a\\\\' AS x, %s;\n",
    "SELECT * FROM t WHERE p LIKE '%%\\' ESCAPE '\\' AND k = %s;\n",
    "INSERT INTO t VALUES (1, 'it\\'s ok', %s);\n",
])
def test_r2_a_tsql_string_that_ends_with_a_backslash_closes_and_the_next_string_is_wiped(home, src):
    value = "'Kontakt: Herr %s prueft das Angebot'" % PERSON
    out, _ = _run(home, "r2.sql", (src % value).encode("utf-8"))
    assert out is not None and SURNAME not in out
    assert "'Kontakt: Herr [person 1] prueft das Angebot'" in out


def test_r3_public_organisations_of_a_code_host_with_a_hyphen_stay():
    text = ("Siehe https://github.com/opentelekomcloud-docs/elastic-cloud-server und "
            "github.com/argoproj-labs/argocd-image-updater und https://github.com/fluxcd-community/helm-charts.git.\n")
    assert _wipe(text) == text
    out = _wipe("Wir legen den Code unter github.com/%s-docs/infra ab.\n" % fx.CODE_HOST_ACCOUNT)
    assert fx.CODE_HOST_ACCOUNT not in out, "an unknown account stays a name with any suffix"


def test_r4_a_metric_pair_and_a_path_keep_the_word_after_the_slash():
    first = fx.MEETING_FIRSTS
    assert _collect("CPU avg/Max pro Tag, Latenz p95/Max, siehe images/%s und src/%s/main.py.\n"
                    % (first[3], first[7])) == [[]]
    assert _collect("Werte min/Max und cpu/Max, siehe https://example.org/blog/%s heute.\n" % first[4]) == [[]]
    assert _collect("Bitte bis morgen an support/%s schicken.\n" % fx.HOST_FIRST) == [[fx.HOST_FIRST]]
