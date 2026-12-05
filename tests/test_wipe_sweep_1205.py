"""The sweep of 2026-12-05 over the open wipe asks (tcp-xjg4, tcp-bytg, tcp-7c7b, tcp-s5i3) and the meeting cases of
the wipe pack that leaked.

What the release of 2026-12-02 had fixed stays fixed (tests/test_wipe_class_1202.py, tests/test_intake_wipe_1129.py).
What it left, each a class with the shapes that showed it:

1. A first name of the list next to a word of the sentence that is no name: after a noun or a word that opens the
   sentence, before a German particle, with a genitive s.
2. A first name no list holds, read from the words of a sentence about a person.
3. A company no legal form gives away: before IT in every spelling of a speech recognition, after "arbeitet bei".
4. The place of a site, the name of a hotel, a mail address said in words.
5. The domain of an internal host name and of a Windows account.
6. The name over a block of a list in notes without marks; a German noun after a first name is no surname.
7. A code file without a name and without a secret comes through an import as written: the usage text of a tool
   names no company, a message about a secret holds none, a sentence with "name:" lists no logins.

Every value here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import ast
import re

import pytest

from awb import cleanlogs, intake, wipe
from awb.intake.wipe import lexicon
from tests import fixtures as fx

FIRSTS = fx.MEETING_FIRSTS
LASTS = fx.MEETING_LASTS
UNLISTED, UNLISTED_TWO = fx.UNLISTED_FIRSTS
BRAND = fx.SERVICE_BRAND
PRODUCT = fx.INVENTED_PRODUCT
TOOL = fx.INVENTED_TOOL

TALK = ("Besprechung zur Migration, Transkript der Aufnahme. Wir haben die Server und das Netz besprochen und dann "
        "die Kosten.\n\nSPEAKER 1: Wie ist der Stand bei der Firewall und beim Backup, läuft das alles durch?\n")
TALK_END = ("\nSPEAKER 1: Gut, das Backup läuft durch und die Firewall ist noch nicht fertig, das klären wir mit dem "
            "Kunden in der nächsten Woche.\n")
TALK_EN = ("Migration meeting, transcript of the recording. We talked about the servers and the network and then "
           "about the cost.\n\nSPEAKER 1: What is the state of the firewall and of the backup, does it all run?\n")
TALK_EN_END = ("\nSPEAKER 1: Good, the backup runs and the firewall is not done yet, we clear that with the customer "
               "next week.\n")
KEPT_DE = ("Backup", "Firewall", "Kunden", "Woche", "SPEAKER 1:")
KEPT_EN = ("backup", "firewall", "customer", "SPEAKER 1:")
NOTES = ("# Besprechungsnotizen " "Migration\n\nDer Kunde betreibt zwei Standorte mit je einem Serverraum und möchte in "
         "die Cloud wechseln. Die " "Server sind alt und die Lizenzen laufen aus. Das " "Zielbild sieht eine VPC mit drei "
         "Subnetzen vor und nicht mehr.\n\n## Action " "Items\n\n")


def _body(text: str) -> str:
    return text.split("- notes:", 1)[1].split("\n", 2)[2]


def _import(home, tmp_path, name: str, text: str):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    return res, copy


def _gone(body: str, *values: str) -> None:
    for i, value in enumerate(values):
        assert value.casefold() not in body.casefold(), "value %d is still in the copy" % i


def _talk(home, tmp_path, line: str, english: bool = False) -> str:
    text = (TALK_EN + line + TALK_EN_END) if english else (TALK + line + TALK_END)
    _, copy = _import(home, tmp_path, "transcript.txt", text)
    body = _body(copy)
    for kept in (KEPT_EN if english else KEPT_DE):
        assert kept in body, kept
    return body


# --------------------------------------------------------------------------- 1: a listed first name in a sentence


LISTED = {
    "after a noun of a person": ("ME: Das hat bei uns der Kollege %s aufgebaut.", FIRSTS[5], "aufgebaut"),
    "after a noun that opens the sentence": ("ME: Vom " "Kollegen %s kam dazu noch nichts.", FIRSTS[5], "kam dazu"),
    "after a word that opens the sentence": ("ME: Wie %s gestern gesagt hat, bleibt das so.", FIRSTS[6], "gestern"),
    "after laut": ("ME: Laut %s ist das Zertifikat abgelaufen.", FIRSTS[3], "Zertifikat"),
    "before vom and a team": ("ME: %s vom Netzwerkteam sagt, das geht.", FIRSTS[0], "Netzwerkteam"),
    "before an article": ("ME: Dann gibt %s den Schlüssel an das Team weiter.", FIRSTS[9], "Schlüssel"),
    "with a genitive s": ("ME: %ss Skript startet die Pods neu.", FIRSTS[5], "Skript"),
    "after als": ("ME: Als %s noch da war, lief das über ihn.", FIRSTS[9], "noch da war"),
}


@pytest.mark.parametrize("shape", sorted(LISTED))
def test_a_listed_first_name_next_to_a_word_of_the_sentence_is_wiped(home, tmp_path, shape):
    sentence, name, kept = LISTED[shape]
    body = _talk(home, tmp_path, sentence % name)
    _gone(body, name)
    assert re.search(r"\[(?:person|name) 1\]", body) and kept in body


def test_a_product_named_like_a_person_after_its_vendor_and_a_first_name_that_is_a_word_stay():
    # the rule alone: a vendor word before the name, a name that is a word with no noun of a person before it, a
    # surname after the name (the run rule's business) and a foreign particle (the particle rule's)
    rule = wipe.proposed._first_name_in_sentence_candidates

    class Nothing:
        def hit(self, a, b):
            return False

    for text in ("Dafür nutzen wir Apache %s als Container." % FIRSTS[7],
                 "Der " "Wert " "Max der Tabelle ist zu hoch.",
                 "Der " "Kollege %s %s hat das gebaut." % (FIRSTS[5], LASTS[6]),
                 "Die " "Stückliste, also die Bill of Materials, fehlt noch."):
        assert rule(text, Nothing()) == [], text
    text = "Das macht der Kollege " "Mark dann morgen."
    assert [text[s.start:s.end] for s in wipe.collect(text, [], wipe.WipeState())] == ["Mark"]
    text = "Das " "Projekt " "Mark läuft noch und die Deutsche " "Mark ist Geschichte."
    assert wipe.collect(text, [], wipe.WipeState()) == []


# --------------------------------------------------------------------------- 2: a first name no list holds


UNLISTED_SHAPES = {
    "after mein Kollege": ("ME: Mein " "Kollege %s hat das damals eingerichtet.", False),
    "after die Kollegin": ("ME: Die " "Kollegin %s ist dafür zuständig.", False),
    "after unser Chef, der": ("ME: Das entscheidet am Ende unser Chef, der %s.", False),
    "the contact": ("ME: Ansprechpartner ist bei uns %s.", False),
    "on holiday": ("ME: %s ist diese Woche im Urlaub.", False),
    "talked to on the phone": ("ME: Ich habe gestern mit %s telefoniert, der schickt die Liste.", False),
    "before a relative clause": ("ME: Das macht bei uns %s, der ist seit Jahren dabei.", False),
    "to be invited": ("ME: Da müsste man den %s mal einladen.", False),
    "perfect of saying": ("SPEAKER 2: Und was hat %s dazu gemeint?", False),
    "my colleague": ("ME: My colleague %s set that up last year.", True),
    "talked to": ("ME: I talked to %s yesterday, he sends the list.", True),
    "possessive before a thing": ("ME: That is %s's script, nobody else knows it.", True),
}


@pytest.mark.parametrize("shape", sorted(UNLISTED_SHAPES))
def test_an_unlisted_first_name_is_read_from_the_words_of_the_sentence(home, tmp_path, shape):
    sentence, english = UNLISTED_SHAPES[shape]
    body = _talk(home, tmp_path, sentence % UNLISTED, english)
    _gone(body, UNLISTED)
    assert "[person 1]" in body


def test_the_name_goes_in_every_place_once_one_sentence_gave_it_away(home, tmp_path):
    # "ein Thema für X" alone says nothing of a person; the sentence before does, and the learned form carries it
    lines = ("ME: Ich habe mit %(n)s gesprochen.\nSPEAKER 2: Gut.\nME: Das ist dann eher ein Thema für %(n)s.\n"
             % {"n": UNLISTED})
    body = _talk(home, tmp_path, lines)
    _gone(body, UNLISTED)
    assert set(re.findall(r"\[person \d+\]", body)) == {"[person 1]"}
    assert "ein Thema für [person 1]" in body


HARMLESS = (
    "ME: Wie ist das bei %s, geht das dort auch so?" % PRODUCT,
    "ME: %s macht das automatisch, da müssen wir nichts tun." % PRODUCT,
    "ME: Dafür nehmen wir %s und das Monitoring läuft über Grafana." % PRODUCT,
    "ME: Das macht bei uns die Konzern-IT, die Schatten-IT ist ein Problem und die Gruppen-IT hilft.",
    "ME: Das " "Hotel in der Nähe ist ausgebucht, der Standort in Deutschland bleibt.",
)
HARMLESS_EN = (
    "ME: We use a tool called %s for that." % PRODUCT,
    "ME: %s's API returns the list and I am looking at %s right now." % (PRODUCT, PRODUCT),
    "ME: The pods talk to redis.default.svc.cluster.local and the code calls threading.local() once.",
)


def test_a_product_in_the_same_sentences_stays(home, tmp_path):
    body = _talk(home, tmp_path, "\n".join(HARMLESS))
    for line in HARMLESS:
        assert line in body, line
    assert not re.search(r"\[(?:person|company|place|name) \d+\]", body)
    body = _talk(home, tmp_path / "en", "\n".join(HARMLESS_EN), english=True) if (tmp_path / "en").mkdir() is None \
        else ""
    for line in HARMLESS_EN:
        assert line in body, line
    assert not re.search(r"\[(?:person|company|place|name) \d+\]", body)


# --------------------------------------------------------------------------- 3: a company with no legal form


def test_a_company_before_it_is_wiped_in_every_spelling_it_was_heard_in(home, tmp_path):
    heard = fx.SERVICE_BRAND_HEARD
    lines = ("ME: Früher hat das die %s IT gemacht.\nSPEAKER 2: Die %s-IT hat den Server aufgebaut.\n"
             "ME: Ja, %s IT, genau, und die %s IT hat auch die Firewall, also %s it.\n"
             % (heard[0], heard[1], heard[2], heard[3], BRAND.lower()))
    body = _talk(home, tmp_path, lines)
    _gone(body, BRAND, *heard)
    assert len(re.findall(r"\[company \d+\]", body)) == 5
    assert "hat den Server aufgebaut" in body


def test_a_company_after_works_at_is_wiped(home, tmp_path):
    body = _talk(home, tmp_path, "SPEAKER 2: Ich bin %s und leite die IT bei %s. Wir haben letztes Jahr die "
                                 "SAP-Landschaft umgezogen.\n" % (FIRSTS[3], fx.MEETING_BRANDS[2]))
    _gone(body, FIRSTS[3], fx.MEETING_BRANDS[2])
    assert "SAP-Landschaft" in body
    body = _talk(home, tmp_path / "en", "SPEAKER 2: Hi, I'm %s, I lead infrastructure at %s. We moved the SAP "
                                        "landscape last year.\n" % (FIRSTS[3], BRAND), english=True) \
        if (tmp_path / "en").mkdir() is None else ""
    _gone(body, FIRSTS[3], BRAND)


# --------------------------------------------------------------------------- 4: sites, hotels, a spelled address


def test_the_place_of_a_site_and_the_name_of_a_hotel_are_wiped(home, tmp_path):
    hotel, chain, place, town = fx.MEETING_BRANDS[3], fx.MEETING_BRANDS[2], fx.MEETING_PLACES[0], fx.MEETING_PLACES[1]
    lines = ("ME: Wir übernachten im Hotel %s am Bahnhof.\nME: Die anderen sind im %s Hotel in %s untergebracht.\n"
             "ME: Das " "Rechenzentrum in %s hat zwei Räume und ein Notstromaggregat.\n" % (hotel, chain, place, town))
    body = _talk(home, tmp_path, lines)
    _gone(body, hotel, chain, place, town)
    for kept in ("Hotel", "Bahnhof", "Rechenzentrum", "Notstromaggregat"):
        assert kept in body, kept
    assert "[place 1]" in body


def test_a_mail_address_said_in_words_is_wiped(home, tmp_path):
    first, last, brand = FIRSTS[6].lower(), LASTS[6].lower(), BRAND.lower()
    body = _talk(home, tmp_path, "SPEAKER 2: Schick das Grobkonzept bitte an %s punkt %s at %s punkt example.\n"
                 % (first, last, brand))
    _gone(body, first, last, brand)
    assert "Grobkonzept" in body


# --------------------------------------------------------------------------- 5: the domain of an internal host


def test_the_domain_of_an_internal_host_name_is_wiped_and_the_host_stays_readable(home, tmp_path):
    label = fx.INTERNAL_DOMAIN_LABEL
    lines = ("ME: Der tägliche Dump geht auf %s als Backup-Ziel.\nME: Die alte Freigabe liegt auf %s.\n"
             "ME: Der " "Dienst läuft als %s und die Domäne heißt %s.local.\n"
             % (fx.INTERNAL_HOST, fx.INTERNAL_HOST_AD, fx.WINDOWS_ACCOUNT, label))
    body = _talk(home, tmp_path, lines)
    _gone(body, label)
    assert re.search(r"srv-bkp01\.\[company \d+\]\.local", body), "the host label and the top-level label stay"
    assert re.search(r"\[company \d+\]\\svc_backup", body)
    assert len(set(re.findall(r"\[company \d+\]", body))) == 1, "one organisation, one token"


def test_an_attribute_of_code_and_a_generic_internal_name_are_no_domain():
    rule = wipe.proposed._internal_domain_candidates

    class Nothing:
        def hit(self, a, b):
            return False

    for text in ("ctx = threading.local()", "self.internal = True", "rows = df.loc[0]", "cfg.domain = value",
                 "redis.default.svc.cluster.local", "printer.example.local", "magic = b\"QFI\\xfb\"",
                 "reg add HKLM\\Software\\Vendor", "ip-10-0-0-1.eu-west-1.compute.internal", "BUILTIN\\Administrators",
                 "user.home", "app02.lab.local"):
        assert rule(text, Nothing()) == [], text


# --------------------------------------------------------------------------- 6: notes without marks


def test_the_name_over_a_block_of_action_items_is_wiped_without_marks(home, tmp_path):
    text = NOTES + "%s %s\n- Firewall-Regeln prüfen\n- VPN testen\n\nNetzwerk\n- Backup prüfen\n" % (UNLISTED, LASTS[2])
    _, copy = _import(home, tmp_path, "notes.md", text)
    body = _body(copy)
    _gone(body, UNLISTED, LASTS[2])
    for kept in ("Action " "Items", "Firewall-Regeln", "VPN", "Netzwerk"):
        assert kept in body, kept
    if lexicon._GERMAN_LOCAL:   # the long noun of the heading is a word only to the local German list
        assert "Besprechungsnotizen" in body


def test_a_german_noun_after_a_first_name_is_no_surname(home, tmp_path):
    body = _talk(home, tmp_path, "ME: Dann schickt %s Zugangsdaten an das Team.\n" % FIRSTS[7])
    _gone(body, FIRSTS[7])
    assert re.search(r"\[(?:person|name) 1\] Zugangsdaten an das Team", body)


# --------------------------------------------------------------------------- 7: a code file comes through as written


TOOL_PY = '''"""`%(t)s solutions build`: build a package.

    %(t)s solutions build SLUG [--major] [--project DIR]
    %(t)s solutions status [SLUG] [--offline]
    %(t)s systems list

The comparing form of a service name: lower case, letters and digits only, plural and -er endings taken off.
"""
import sys

REFUSED = ("refused: %%s has no write credential: %(t)s/tenant/%%s/write/ak and write/sk")


def check(alias, built):
    if not built:
        raise SystemExit("package %%s has no built version; run %(t)s solutions build first" %% alias)
    if alias == "both":
        raise SystemExit("%%s holds a write key and a write login in pass: pass rm one of them first" %% alias)
    print("%(t)s solutions: %%s" %% alias, file=sys.stderr)
    return REFUSED %% (alias, alias)
''' % {"t": TOOL}


def test_a_code_file_without_a_name_and_without_a_secret_comes_through_as_written(home, tmp_path):
    ast.parse(TOOL_PY)
    res, copy = _import(home, tmp_path, "%s_solutions.py" % TOOL, TOOL_PY)
    body = _body(copy)
    assert body.strip("\n") == TOOL_PY.strip("\n"), "the copy of a code file with no name and no secret is the file"
    ast.parse(body)
    assert "copy check" not in copy


def test_a_real_secret_and_a_registered_name_still_leave_a_code_file(home, tmp_path):
    secret = "Qz7" + "-" + "vK29" + "xLp4" + "Tn81"
    source = TOOL_PY + '\nPASSWORD = "%s"\n# offer for %s, ask %s\n' % (secret, fx.CUSTOMER_FORMS[0], fx.PERSON_FORMS[0])
    res, copy = _import(home, tmp_path, "%s_solutions.py" % TOOL, source)
    body = _body(copy)
    _gone(body, secret, fx.CUSTOMER_FORMS[0], fx.PERSON_FORMS[0])
    assert fx.CUSTOMER_CODE in body
    ast.parse(body)
    assert "%s solutions build SLUG [--major] [--project DIR]" % TOOL in body


def test_a_message_about_a_secret_in_code_holds_none_and_a_secret_does():
    guard = intake.code_secret_guard("py")
    from collections import Counter

    for line in ('x = "refused: %s has no write credential: store/%s/write/ak and more"\n',
                 'raise E("holds no lab key and no secret: pass rm the lab/ and secret/")\n',
                 'log("the token: %s" % tok)\n'):
        counts: Counter = Counter()
        assert cleanlogs.wipe_secrets(line, counts, guard) == line and not counts, line
    for line in ('msg = "token' + ': abc123' + 'def456ghi789"\n', '# pass' + 'word: ' + 'Sommer' + '2024!x\n',
                 'pass' + 'word = "sommer' + 'regen"\n'):
        counts = Counter()
        assert "[secret]" in cleanlogs.wipe_secrets(line, counts, guard) and counts["secret"] == 1, line
    # outside a code copy the rule is the one of before
    counts = Counter()
    assert "[secret]" in cleanlogs.wipe_secrets("no secret: pass rm the lab/ and secret/\n", counts)


def test_the_usage_text_of_a_tool_names_no_company_in_a_document_either(home, tmp_path):
    text = ("# %(t)s\n\nDas Werkzeug baut die Pakete der Lösungen und prüft sie. Es läuft auf dem Server und "
            "braucht kein Netz. Die " "Befehle stehen hier, einer je Zeile, mit ihren Optionen und nicht mehr.\n\n"
            "    %(t)s solutions build SLUG [--major]\n    %(t)s systems list\n\n$ %(t)s solutions status --offline\n"
            % {"t": TOOL})
    _, copy = _import(home, tmp_path, "usage.txt", text)
    body = _body(copy)
    assert "%s solutions build SLUG [--major]" % TOOL in body and "%s solutions status --offline" % TOOL in body
    assert "[company" not in body


@pytest.mark.parametrize("line", ("ME: das läuft bei %s und die rechnung kommt von dort.",
                                  "ME: das macht die %s, die haben das netz.",
                                  "ME: und %s schickt die rechnung."))
def test_a_company_in_lower_case_is_wiped_wherever_it_stands_in_the_sentence(home, tmp_path, line):
    # the rule read the words in pairs and found the brand only as the first word of one
    body = _talk(home, tmp_path, line % fx.LOWER_TELECOM + "\n")
    _gone(body, fx.LOWER_TELECOM_BRAND)


def test_the_surname_of_a_handle_goes_with_its_first_name_and_a_decorator_stays(home, tmp_path):
    handle = "%s.%s" % (FIRSTS[5].lower(), LASTS[5].lower())
    body = _talk(home, tmp_path, "@%s please check the security group rules before the go-live\n" % handle,
                 english=True)
    _gone(body, LASTS[5], FIRSTS[5])
    assert "security group rules" in body
    for code in ("@pytest.mark.parametrize('x', [1])\ndef f(): pass", "@app.route('/x')"):
        assert wipe.collect(code, [], wipe.WipeState()) == [], code


def test_a_service_name_a_pair_of_ids_and_a_font_list_are_no_person(home, tmp_path):
    for text in ('{"name": "diskreader", "params": {"bucket": 1}}', "name: sqlbackup\n", "user: dbadmin\n",
                 "it does not know (REQ-BVUH, REQ-SEDA)", "body{font-family:Calibri,Arial,sans-serif;margin:0}"):
        assert wipe.collect(text, [], wipe.WipeState()) == [], text
    # the login of a person under the same label and a surname with its first name stay names
    pair = "%s, %s" % (LASTS[4], FIRSTS[4])
    for text in ("name: %s\n" % fx.LOGIN_SHORT, "Teilnehmer: %s\n" % pair):
        assert wipe.collect(text, [], wipe.WipeState()), "a name is no longer found"
    # a module named in the docstring of another one keeps its name in the code of both
    source = ('"""The reader of a volume.\n\nThe key service starts it with {"name": "diskreader", "params": {"bucket"}}'
              ' (REQ-BVUH, REQ-SEDA).\n"""\nfrom tools import diskreader\n\nSTYLE = "body{font-family:Calibri,Arial,'
              'sans-serif}"\nSCRIPT = "reads with {{secret:obs-ak}} and ${secret:obs-sk}"\n\n\ndef run():\n'
              '    return diskreader.read()\n')
    _, copy = _import(home, tmp_path, "starter.py", source)
    assert _body(copy).rstrip("\n") == source.rstrip("\n")
