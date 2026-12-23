"""A name that stands alone in a document, a login and a name inside a host name (the blind pack of 2026-12-23).

The blind second pack (calibration/redteam/wipe/cases_blind.py, written without a view of the rules) leaked in 86 of
150 cases. Its classes: a surname, a town or a supplier that stands alone in a document that is no talk; the same
word in capitals or inside a host, zone or rule name; the login of a person (after a cue, as an initial and the
surname, without umlauts, a Russian name in Latin letters); and capitalised Russian words of a document that were
read as names. The names come from tests/fixtures.py.
"""
from __future__ import annotations

import pytest

from awb import dewords
from awb.intake.wipe import learned, lexicon, lone, talk
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

RUSSIAN_WORDS = """заметки по проекту пересылаю запрос от нужно открыть доступ сертификат выпускал в прошлом году он сейчас
на больничном просила банк клиент разрешить площадка серверная приказом ознакомлены согласовал стороны файловый
показатели эскалация отчётность назначение бухгалтерия реквизиты приложение к договору договорились о следующем
почта ответственный каталог и запись журнал""".split()
"""The small Russian dictionary of these tests: every plain word of their texts, so that they run the same on a
machine without the dictionaries of the host (the check C-727 of 2026-12-23 ran without them)."""


GERMAN_WORDS = frozenset("mess bruch kabel hof schalt feld".split())
"""The words of the long German list that the compounds of these tests are made of (Messbruch, Kabelhof,
Schaltfeld): the hand list does not hold them all."""


def _clear():
    for module in (lone, talk, lexicon):
        for value in vars(module).values():
            if hasattr(value, "cache_clear"):
                value.cache_clear()


@pytest.fixture(autouse=True)
def dictionaries(monkeypatch):
    """The long German list counts as read and the Russian dictionary is the small one above."""
    small = dewords.Russian([(w, "") for w in RUSSIAN_WORDS], [])
    part = lone._part
    monkeypatch.setattr(lone, "german_ready", lambda: True)
    monkeypatch.setattr(lone, "_part", lambda low: low in GERMAN_WORDS or part(low))
    monkeypatch.setattr(talk, "_russian_words", lambda: small)
    _clear()
    yield
    _clear()   # nothing fills the caches again before monkeypatch puts the real dictionaries back

SURNAME = fx.BLIND_LASTS[8]             # English shape
GERMAN = fx.BLIND_LASTS[2]              # with an umlaut
PLACE = fx.BLIND_PLACES[6]
BRAND = fx.BLIND_BRANDS[2]
RU = fx.BLIND_CYRILLIC_LASTS[2]
RU_FEM = fx.BLIND_CYRILLIC_LASTS[3]
RU_PLACE = fx.BLIND_CYRILLIC_PLACES[1]
FIRST = fx.BLIND_FIRSTS[2]


def _wiped(text: str) -> list[str]:
    state = rs.WipeState()
    rs.learn(state, text, [], [])
    return [text[w.start:w.end] for w in rs.collect(text, [], state)]


def _gone(text: str, *names: str) -> bool:
    wiped = " ".join(_wiped(text))
    return all(n in wiped for n in names)


@pytest.mark.parametrize("line", [
    "- Yesterday {s} confirmed that the order is with procurement, expected lead time 6 weeks.",
    "We cannot use 10.64.0.0/14 for the VPC, it overlaps with the warehouse network in {p}.",
    "Seit 22:14 Uhr ist die Anbindung über MPLS am Standort {p} gestört.",
    "| A-040 | Action | Order a second port at the {p} data centre | 2026-12-18 | In progress |",
    "| 104 | ALLOW-ADMIN-SSH | ZONE-MGMT | ZONE-SRV | SSH | accept | requested by {s} |",
    "Peer is managed by {b}, I have opened a case with them, reference 5-7741.",
    "3) Kunde {b} meldet langsame VPN-Einwahl seit 05:30, noch kein Ticket, bitte beobachten.",
])
def test_a_word_no_list_knows_goes_where_it_stands_alone_in_a_document(line):
    text = "Notes of the migration project\n\n" + line.format(s=SURNAME, p=PLACE, b=BRAND) + "\n"
    assert any(n in " ".join(_wiped(text)) for n in (SURNAME, PLACE, BRAND))


@pytest.mark.parametrize("line, name", [
    ("Пересылаю запрос от {n}а. Нужно открыть доступ по VPN.", fx.BLIND_CYRILLIC_LASTS[0]),
    ("Сертификат выпускал {n} в прошлом году, он сейчас на больничном.", RU),
    ("| 3 | BANK-CLIENT | LAN | TCP 443 | разрешить | банк-клиент, просила {n} |", RU_FEM),
    ("Площадка: {n}, серверная № 2", RU_PLACE),
    ("С приказом ознакомлены: {n}", RU.upper()),
])
def test_a_russian_word_the_dictionary_does_not_hold_goes(line, name):
    assert _gone("Заметки по проекту\n\n" + line.format(n=name) + "\n", name)


@pytest.mark.parametrize("word", [
    "Faserbruch", "Patchfeld", "Richtfunk", "Netzleittechnik", "Führungskraft", "Zeitleiste", "Anmeldename",
    "Portgruppe", "Dienstkonten", "Postfachgrößen", "Resyncing", "Reimage", "Criticality", "Powerstate", "Spooler",
    "Patchday", "Zabbix", "Commvault", "Robocopy", "Latitude", "Blockers", "Organisation", "Rufbereitschaft",
])
def test_a_form_or_a_compound_of_known_words_and_a_product_stay(word):
    for line in ("Stand heute: %s ist geprüft und dokumentiert.", "| 12 | %s | offen | bitte prüfen |",
                 "The team checked %s again on Monday."):
        assert word not in " ".join(_wiped("Projektnotizen\n\n" + line % word + "\n")), line


@pytest.mark.parametrize("word", ["Согласовал", "Стороны", "Файловый", "Показатели", "Эскалация", "Отчётность",
                                  "Назначение", "Бухгалтерия", "Реквизиты"])
def test_a_capitalised_russian_word_of_the_dictionary_is_a_known_word(word):
    assert lexicon._known_word(word)
    for line in ("## %s", "| %s | VPN | Почта |", "%s договорились о следующем."):
        assert word not in " ".join(_wiped("Приложение к договору\n\n" + line % word + "\n")), line


def test_a_russian_surname_shape_and_a_first_name_are_no_dictionary_words():
    for name in (RU, RU_FEM, fx.BLIND_CYRILLIC_LASTS[0], fx.BLIND_CYRILLIC_FIRSTS[0]):
        assert not lexicon._russian_dictionary_word(name.casefold())


def test_a_name_tail_never_makes_a_compound_of_known_words():
    for name in fx.COMPOUND_SURNAMES + (PLACE, SURNAME, BRAND, fx.BLIND_LASTS[0]):
        assert not lone.known_form(name.casefold()), name
    assert lone.known_form("powerstate") and lone.known_form("resyncing")
    assert not lone.known_form("messbruch") and lone._compound("messbruch", 2, any_tail=True)


def test_a_compound_with_a_name_tail_is_a_noun_after_an_article_and_a_tool_stays():
    text = "Notizen\n\nDer Zugang liegt am Kabelhof, der Messbruch am Schaltfeld ist behoben. Messbruch in Kabelhof.\n"
    assert _wiped(text) == []
    product = fx.INVENTED_PRODUCT
    text = "Notizen\n\nDafür nehmen wir %s und das Monitoring. Bei %s geht das auch so.\n" % (product, product)
    assert product not in " ".join(_wiped(text))


@pytest.mark.parametrize("line, login", [
    ("User {v}", "mkwiddel"),
    ("# prod.tfvars - changed by {v} on 2026-12-09", "fdrabnitz"),
    ("EventID=4624 TargetUserName={v} WorkstationName=DC02", "juxenhagen"),
    ("CEF:0|admin login|3|duser={v} src=10.31.4.118", "bfloerzinger"),
    ("sAMAccountName: {v}", "dquendelmann"),
    ("[16:40:31] <{v}> anyone know why prod-db-02 is in maintenance?", "tquarnsby"),
    ("\"body\": \"[~{v}] can you estimate the rewrite?\"", "tquarnsby"),
    ("Account name: ext-{v}. The account is disabled on the end date.", "pgzybranski"),
    ("# angelegt 2025, zuletzt geändert 03.12.2026 durch {v}", "nknyp"),
])
def test_the_login_after_its_cue_is_a_person(line, login):
    # the logins are an initial and an invented surname of the fixtures in the spelling of a login
    lasts = [learned.login_spellings(x) for x in fx.BLIND_LASTS + fx.MEETING_LASTS]
    assert any(login[1:] in s for s in lasts), login
    text = "# notes\n" + line.format(v=login) + "\n"
    assert login in _wiped(text)


@pytest.mark.parametrize("line", [
    "User root", "User backup", "owner: postgres", "changed by admin on 2026-12-09", "username: service",
    "duser=system src=10.0.0.1", "/" + "home/ubuntu/bin/run.sh", "created by terraform", "owner: platform-team",
    "account: monitoring", "reviewed by security",
])
def test_a_system_user_or_a_word_after_a_login_cue_stays(line):
    assert _wiped("# notes\n" + line + "\n") == []


@pytest.mark.parametrize("ident, piece", [
    ("fw-{p}-edge-01", PLACE.lower()),
    ("CL-{P}-PROD", PLACE.upper()),
    ("sg-{b}-lims-app", BRAND.lower()),
    ("NB-{S}-07", fx.BLIND_LASTS[4].upper()),
    ("feature/h{s}-dns-zones", fx.BLIND_LASTS[3].lower()),
])
def test_a_piece_of_a_host_or_rule_name_no_list_knows_goes(ident, piece):
    name = ident.format(p=PLACE.lower(), P=PLACE.upper(), b=BRAND.lower(), S=fx.BLIND_LASTS[4].upper(),
                        s=fx.BLIND_LASTS[3].lower())
    wiped = " ".join(_wiped("Configuration item: %s is down since 05:30.\n" % name))
    assert piece in wiped


@pytest.mark.parametrize("ident", ["rt-core-edge-02", "kube-proxy", "pre-shared-key", "k8s-node-pool-01",
                                   "vmware-tools", "HOST-JUMP-01", "ZONE-APP", "ALLOW-ADMIN-SSH", "prod-db-02",
                                   "srv-backup-01", "TCP-1521", "x86-64", "eu-de-01"])
def test_an_identifier_of_known_pieces_stays(ident):
    assert _wiped("Configuration item: %s is down since 05:30.\n" % ident) == []


def test_a_lone_name_also_goes_in_capitals_and_inside_a_host_name_later():
    text = ("Site list\n\nThe main data centre is in %s.\n\n| VLAN | Name |\n| --- | --- |\n| 30 | CLIENTS-%s |\n"
            "| 31 | srv%s01 |\n" % (PLACE, PLACE.upper(), PLACE.lower()))
    wiped = _wiped(text)
    assert PLACE in wiped and PLACE.upper() in " ".join(wiped) and PLACE.lower() in " ".join(wiped)


def test_login_spellings_of_a_german_a_turkish_and_a_russian_name():
    assert "droeppke" in learned.login_spellings(GERMAN)
    assert "zirbekoglu" in learned.login_spellings(fx.BLIND_LASTS[13])
    assert {"zhurbakenko"} <= learned.login_spellings(RU)
    assert "khlyupenin" in learned.login_spellings(fx.BLIND_CYRILLIC_LASTS[4])


def test_a_learned_person_goes_in_the_spelling_of_a_login_with_an_initial():
    person = " ".join((FIRST, GERMAN))
    text = ("Ansprechpartner ist Herr %s.\n\nKonto adm-t%s, Host nb-%s-01, Ordner \\\\fs01\\T%s\\Projekte.\n"
            % (person, "droeppke", "droeppke", "DROEPPKE"))
    wiped = " ".join(_wiped(text))
    assert "tdroeppke" in wiped and "TDROEPPKE" in wiped and wiped.count("droeppke") >= 2


def test_a_russian_person_goes_in_latin_letters_as_a_login():
    person = " ".join((fx.BLIND_CYRILLIC_FIRSTS[2], fx.BLIND_CYRILLIC_PATRONYMICS[2], RU))
    text = "Ответственный: %s.\n\nКаталог /srv/data/zhurbakenko и запись adm-szhurbakenko.\n" % person
    wiped = " ".join(_wiped(text))
    assert "szhurbakenko" in wiped and wiped.count("zhurbakenko") >= 2


def test_a_prefixed_account_and_a_syslog_mnemonic():
    login = "t" + learned_login(fx.BLIND_LASTS[5])
    text = "# notes\nKonto angelegt   Benutzer ext.%s (Dienstleister)\n" % login
    assert login in _wiped(text)
    assert _wiped("# notes\nKonto ext-backup und adm-monitoring sind Dienstkonten.\n") == []
    log = "Dec 13 21:09:14 sw-core01 %LINK-3-UPDOWN: Interface down\nDec 13 21:09:15 rt-wan01 %BGP-5-ADJCHANGE: neighbor Down\n"
    assert _wiped(log) == []


def learned_login(last: str) -> str:
    return sorted((x for x in learned.login_spellings(last) if x.isascii()), key=len)[-1]


# --------------------------------------------------------------------------- without the dictionaries of the host

def test_without_a_dictionary_no_lone_word_is_searched(monkeypatch):
    """C-727: the check ran without the long lists and ordinary nouns went as names. Each alphabet is searched only
    with its dictionary; without one the finder works as it did before the lone words."""
    line = "Notes of the migration project\n\nThe range overlaps with the warehouse network in %s.\n" % PLACE
    russian = "Заметки по проекту\n\nСертификат выпускал %s в прошлом году.\n" % RU
    login = "# notes\nUser t%s\n" % learned_login(fx.BLIND_LASTS[5])
    assert _wiped(line) and _wiped(russian) and _wiped(login)
    monkeypatch.setattr(lone, "german_ready", lambda: False)
    assert _wiped(line) == [] and _wiped(login) == [] and _wiped(russian)
    monkeypatch.setattr(lone, "russian_ready", lambda: False)
    assert _wiped(russian) == []
    person = " ".join((FIRST, GERMAN))
    text = "Ansprechpartner ist Herr %s.\n\nKonto adm-tdroeppke.\n" % person
    assert "droeppke" not in " ".join(_wiped(text))        # no login spelling of a learned name either
