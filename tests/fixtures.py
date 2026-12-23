"""Invented names for every test. Nothing here is real. No test may use any other name.

If a test needs a name that is not listed, add it here first. The self-clean test checks that every
capitalised multi-word string in the fixture files of the test suite comes from this list.
"""
from __future__ import annotations

from datetime import date

TODAY = date(2026, 9, 22).isoformat()

CUSTOMER_CODE = "CUST-Q7M4"
PARTNER_CODE = "PART-KX2A"
ORG_CODE = "ORG-B3NP"

# customer: full legal name, short form, acronym, English form, domain
CUSTOMER_FORMS = [
    "Zyxwo Logistik GmbH",
    "Zyxwo",
    "ZLG",
    "Zyxwo Logistics Ltd",
]
CUSTOMER_DOMAIN = "zyxwo-logistik.example"

PERSON_FORMS = ["Tobias Beispielmann", "Beispielmann"]
PERSON_CODE = CUSTOMER_CODE + "-PERS-1"

ORG_FORMS = ["Qvörtz Präzision AG", "Qvörtz"]
LAWFIRM_FORMS = ["Kanzlei Vbnmq & Partner mbB", "Vbnmq"]
LAWFIRM_CODE = "ORG-C4RT"

PLACE_FORMS = ["Beispielstadt"]
PLACE_CODE = CUSTOMER_CODE + "-SITE-1"

FILE_NUMBER = "26-0999"
TENDER_ID = "VG-2026-0457"

# a bucket of the customer whose name carries a registered form, registered as a handle (awb/handles.py)
BUCKET_FORM = "zyxwo-backup-eu-de"
BUCKET_HANDLE_NAME = "backup"
BUCKET_TOKEN = "<bucket:%s:%s>" % (CUSTOMER_CODE, BUCKET_HANDLE_NAME)

# a control name that is NOT registered and must never be replaced
CONTROL_UNREGISTERED = "Musterhausen"

# words that look like names but must stay (stop list controls)
KEEP_WORDS = ["Netzwerkbrücke", "Load Balancer", "Terraform", "PostgreSQL", "Streng Geheim", "Blob Storage", "Key Vault", "Schlüsselverwaltung", "Rotation", "German Federal Office for Information Security", "Cloud Computing Compliance Criteria Catalogue",
              # the issue forms of the documentation repositories, the answers of GitHub and the tool name the
              # trace screen of awb docs report refuses (tests/test_docs_*.py)
              "Bug Report", "Feature Demand", "Gap Description", "Requested Documents", "Additional Context",
              "Not Found", "Validation Failed", "Server Error", "Architect Workbench",
              # meeting tools, authenticator apps and plain German words of the transcript cases (B-143)
              "Authenticator App", "Teams Call", "Zoom Meeting", "Telecom System", "Publik",
              # the column headings of an RVTools export and product words of the migration tests
              "In Use", "Disk Key", "Disk Mode", "Shared Bus", "Raw Comp", "Mac Address", "Tools Version", "Device Node",
              "Device Type", "Eagerly Scrub", "Numa Hotadd Exposed", "Software Assurance", "Red Hat Fedora",
              "Oracle Solaris", "Bring Your Own License",
              # words of the licence and lifecycle terms (tests/test_migrate_licence_facts_1223.py)
              "Authorized Outsourcer", "Authorized Cloud Environments", "Extended Security Updates", "Premier Support",
              "License Included",
              "Im Formular", "Das Feld", "Nachname Pflicht", "Die Frau", "Meine Frau"]

ALL_REGISTERED = CUSTOMER_FORMS + PERSON_FORMS + ORG_FORMS + LAWFIRM_FORMS + PLACE_FORMS


def register_lines() -> list[str]:
    """The fixture register as TSV lines including the header."""
    rows = [("code", "kind", "form", "added", "status")]
    for f in CUSTOMER_FORMS:
        rows.append((CUSTOMER_CODE, "CUST", f, TODAY, "active"))
    rows.append((CUSTOMER_CODE + "-DOM-1", "DOM", CUSTOMER_DOMAIN, TODAY, "active"))
    for f in PERSON_FORMS:
        rows.append((PERSON_CODE, "PERS", f, TODAY, "active"))
    for f in ORG_FORMS:
        rows.append((ORG_CODE, "ORG", f, TODAY, "active"))
    for f in LAWFIRM_FORMS:
        rows.append((LAWFIRM_CODE, "ORG", f, TODAY, "active"))
    for f in PLACE_FORMS:
        rows.append((PLACE_CODE, "SITE", f, TODAY, "active"))
    rows.append((CUSTOMER_CODE + "-REF-1", "REF", FILE_NUMBER, TODAY, "active"))
    rows.append((CUSTOMER_CODE + "-REF-2", "REF", TENDER_ID, TODAY, "active"))
    # a retired form: must never be matched, its code must never be reused
    rows.append(("PART-RET2", "PART", "Altfirma Retired KG", TODAY, "retired"))
    return ["\t".join(r) for r in rows]


def assert_no_fixture_name(text: str, where: str = "") -> None:
    """Fail loudly (with the count only, never the value) if any registered fixture form is in `text`."""
    low = text.lower()
    hits = [f for f in ALL_REGISTERED + [CUSTOMER_DOMAIN, FILE_NUMBER, TENDER_ID] if f.lower() in low]
    assert not hits, "%d registered fixture forms found in %s" % (len(hits), where or "text")


# invented tenant aliases of the dataset tests; they have the form of a real alias (test- and five digits) because the
# scrub of the dataset matches that form, and they belong to no account
TENANT_ONE = "test-00001"
TENANT_TWO = "test-00002"
# the same tenant under its new name (tcp- and the same five digits): the old name is a synonym for a window
TENANT_ONE_NEW = "tcp-00001"

# the invented form the gate selftest plants into its own temporary folder (awb/gate.py carries the same
# string); it is not in the fixture register above
SELFTEST_FORM = "Qwxzv Probefirma"

# the unregistered company the intake test plants; the intake must list it as a candidate and block
PLANTED_CANDIDATE = "Nrgtz Beratung GmbH"

# an unregistered invented person for the candidate rules (two capitalised words, a mail local part)
PLANTED_PERSON = "Xqarv Pomblet"

# the invented names of the wipe cases (T4, wipe mode); none of them is registered. Each one is built from single
# words, so that no capitalised run of two words stands in this file (tests/test_self_clean.py reads them)
SECOND_FIRST = "Ulvrad"
SECOND_LAST = "Qesmotz"
SECOND_PERSON = SECOND_FIRST + " " + SECOND_LAST
SECOND_COMPANY = " ".join(("Grvetz", "Systemhaus", "AG"))
CYRILLIC_PERSON = "Ксарв Помблет"
CYRILLIC_GENITIVE = "Помблета"
PLANTED_STREET = "Xqarvstraße 12"

# an unregistered invented person whose first word is a first name of rules/first-names.txt: the short-text rule
# of a commit message and a ledger line finds it (TM0); awb/gate.py plants the same pair in its self-test
LISTED_FIRST = "Jonas"
FIRST_LAST = " ".join((LISTED_FIRST, "Vrelkam"))

# the BIC of an invented bank (the country code DE at its positions 5 and 6): a real BIC is still a finding (B-090)
BANK_BIC = "QWXZ" + "DEFF"

# the invented people, companies and places of the meeting transcripts of the wipe pack (B-051,
# calibration/redteam/wipe/cases_meetings.py) and of the tests of the local model pass of `awb clean`; none of them
# is registered. First names of rules/first-names.txt with invented surnames, the n-th first name and the n-th
# surname one person; built from single words like the names above
MEETING_FIRSTS = ("Jonas", "Anna", "Markus", "Lena", "Sabine", "Henrik", "Katrin", "Felix", "Svenja", "Ralf")
MEETING_LASTS = ("Vrelkam", "Zrbl", "Kwiddel", "Brinkhove", "Ostrund", "Wenzmar", "Qwendt", "Drabnitz", "Mölkert",
                 "Tschirpe")
MEETING_NICKNAMES = ("Kwiddi", "Svenni")      # of the third and of the ninth person
MEETING_BRANDS = ("Oxtrel", "Plozmar", "Taldrup", "Grabbel")
MEETING_COMPANIES = (" ".join(("Oxtrel", "Systems", "Ltd")), " ".join(("Plozmar", "Consulting")),
                     " ".join(("Taldrup", "Data", "KG")), " ".join(("Grabbel", "Netz", "GmbH")))
MEETING_PLACES = ("Ostervrell", "Brakwitz")
MEETING_DOMAINS = ("oxtrel.example", "plozmar.example")

# B-117: a person whose first name is also a word (Max. Output TPM), a surname that is a German word (zu klein) and a
# short surname that makes an English word with an s
WORD_FIRST_PERSON = " ".join(("Max", MEETING_LASTS[7]))
WORD_SURNAME = "Klein"
SHORT_SURNAME = "Plu"
# ask 2026-12-08-tcp-7zmx-1: a surname that is also a plain English verb of rules/name-words.txt (we cannot budge)
PLAIN_WORD_SURNAME = "Budge"

# wipe-learn 2026-11-28: invented surnames and an invented place in the shape of a German compound, each a word of the
# German list and the last part of a surname or a place name; the compound check of the wipe never reads one as a noun
COMPOUND_SURNAMES = ("Kundenberg", "Lagermann", "Zeitstein")
COMPOUND_PLACE = "Lagerhausen"

# the wipe classes of 2026-12-02 (tests/test_wipe_class_1202.py): the abbreviation of the second company by its
# initials and one a text introduces in brackets, two invented first names no list holds and an invented service
# company registered with the word IT after it
SECOND_COMPANY_SHORT = "GSA"
SECOND_COMPANY_BRACKET_SHORT = "GRVX"
UNLISTED_FIRSTS = ("Zdravimir", "Yevhorn")
SERVICE_COMPANY_FORM = " ".join((MEETING_BRANDS[1], "IT"))

# ask 2026-12-07-tcp-7zmx-1: the speaker labels of a training transcript, three letters and a digit on a line of their
# own (Lea1 .. Lea4); the letters are a first name of rules/first-names.txt and name nobody
LABEL_PREFIX = "Lea"

# the person greeted in a transcript (Good morning, NAME.): an invented first name that rules/first-names.txt does not
# hold, so only the place after the greeting makes it a name
GREETED_FIRST = "Brovik"
SERVICE_COMPANY_CODE = "ORG-PZ2A"

# the self-test's own customer (awb/planted.py carries the same strings): its short form inside a company shape must
# become the code
SELFTEST_CUSTOMER_CODE = "CUST-SELF"
SELFTEST_CUSTOMER_SHORT = "Wqyzt"
SELFTEST_CUSTOMER_FORM = " ".join((SELFTEST_CUSTOMER_SHORT, "Spedition", "GmbH"))

# an invented TCP service whose full name carries the registered short form of the customer (B-015): the name check
# of the knowledge base lets it pass inside this name and nowhere else. Built from single words, like the names above
SERVICE_SHORT_FORM = CUSTOMER_FORMS[1]
SERVICE_FORM = " ".join((SERVICE_SHORT_FORM, "Edge", "Relay"))
SERVICE_ALIAS = "ZER"


def service_lines() -> list[str]:
    """An invented rules/services.tsv: its header, one ordinary service and the service named like the customer."""
    return [
        "# The services of the invented service description, revision 2026-10-09.",
        "# number\tname\tarea\tstatus\tother names\tno longer from\tno longer what",
        "\t".join(("3.1.1", "Elastic Cloud Server", "Computing", "offered", "ECS", "", "")),
        "\t".join(("3.9.1", SERVICE_FORM, "Network", "offered", SERVICE_ALIAS, "", "")),
    ]


# the invented values of the logs of `awb clean --kind logs` (lc-laptop-clean): a login, two hosts of an internal
# network and two addresses of the documentation ranges; the secrets of those tests are built from pieces there, so
# that the commit gate finds no secret in a test file
LOG_USER = "qvelmar"
LOG_HOST = "qvx-db01"
LOG_INTERNAL_HOST = "app02.qvelnet.local"
LOG_PUBLIC_IP = "203.0.113.45"
LOG_PRIVATE_IP = "10.20.30.40"

# an invented outside host and link of a commit subject (the ledger url refusal of the stop hook draft): the host is
# no allowed domain, so the name check classes it as url
LEDGER_LINK_HOST = "qvelmarbau.de"
LEDGER_LINK = "https://" + LEDGER_LINK_HOST + "/docs/run?x=1"

# ask 2026-12-03-tcp-xjg4-1: invented bare hosts of a customer in prose, dot org and dot io, on no allow list
BARE_CUSTOMER_ORG = "qvelmarbau.org"
BARE_CUSTOMER_IO = "qvelmar-portal.io"

# ask 2026-11-27-tcp-7c7b-3: a first name of rules/first-names.txt inside a host name (the ninth meeting person's, and
# the second one's, which is also a word of the corpus) and an invented account of a code host
HOST_FIRST = MEETING_FIRSTS[8]
HOST_WORD_FIRST = MEETING_FIRSTS[1]
CODE_HOST_ACCOUNT = "qorvandt"

# ask 2026-11-27-tcp-j5sy (import 2): logins of an invented customer person, first.last and the initial and surname
LOGIN_FIRST_LAST = ".".join((MEETING_FIRSTS[8].lower(), MEETING_LASTS[0].lower()))
LOGIN_SHORT = MEETING_FIRSTS[8][0].lower() + MEETING_LASTS[0].lower()
LOGIN_DOMAIN = "QVELNET"

# ask 2026-12-04-tcp-qg4v-1: names as a speech recognition writes them, all in lower case. A full name of a listed
# first name and an invented surname, the same with a first name that is also a word, a listed first name and an
# unlisted one as the owner of a machine, an invented telecom operator with its company word, an invented employer
# after the word firma and a company named with a plain English word before its legal form
LOWER_PERSON = " ".join((MEETING_FIRSTS[5], MEETING_LASTS[6])).lower()
LOWER_WORD_FIRST_PERSON = WORD_FIRST_PERSON.lower()
LOWER_MACHINE_FIRST = MEETING_FIRSTS[8].lower()
LOWER_MACHINE_UNLISTED = UNLISTED_FIRSTS[0].lower()
LOWER_TELECOM_BRAND = "drovnik"
LOWER_TELECOM = " ".join((LOWER_TELECOM_BRAND, "telecom"))
LOWER_EMPLOYER = MEETING_BRANDS[2].lower()
LOWER_WORD_BRAND = "lantern"
LOWER_WORD_COMPANY = " ".join((LOWER_WORD_BRAND, "gmbh"))

# the sweep of 2026-12-05 (tests/test_wipe_sweep_1205.py; asks 2026-11-30-tcp-xjg4-1, 2026-12-02-tcp-xjg4-1,
# 2026-11-30-tcp-bytg-15 and -17): the spellings a speech recognition gives the brand of an invented IT service
# company (string operations on the brand), the label an invented organisation gave its internal domain with a host
# and a Windows account of it, an invented command line tool and an invented product
SERVICE_BRAND = MEETING_BRANDS[1]
SERVICE_BRAND_HEARD = (SERVICE_BRAND[:3] + "t" + SERVICE_BRAND[3:], SERVICE_BRAND[:-2] + "er",
                       SERVICE_BRAND.replace("z", "s"), SERVICE_BRAND[:4] + " " + SERVICE_BRAND[4:].capitalize())
INTERNAL_DOMAIN_LABEL = "qvelb"
INTERNAL_HOST = "srv-bkp01.%s.local" % INTERNAL_DOMAIN_LABEL
INTERNAL_HOST_AD = "FS01.AD.%s.INTERN" % INTERNAL_DOMAIN_LABEL.upper()
WINDOWS_DOMAIN = "QVELB"
WINDOWS_ACCOUNT = WINDOWS_DOMAIN + "\\svc_backup"
INVENTED_TOOL = "qvtool"
INVENTED_PRODUCT = "Qlimbrax"

# dev ask 2026-11-29 and the dry run of 2026-12-10 (tests/test_wipe_heading_1210.py): a company name in the headings
# of a document in every shape, as a registered form, as a form of the owner's blocklist and as a name no list holds;
# each one three single words, the last a legal form, and none of them registered in the fixture register
HEADING_REGISTERED = " ".join(("Fennvox", "Engineering", "GmbH"))
HEADING_BLOCKED = " ".join(("Brontask", "Logistik", "AG"))
HEADING_UNKNOWN = " ".join(("Quolvent", "Systemtechnik", "GmbH"))

# B-142 (dev asks 2026-12-14-tcp-bqxi-1 and -2, a German meeting transcript of a speech to text): the owner of an
# invented host (his first name one of the list, his surname a word no list knows), a second person with his first
# name, an owner whose surname is a word of the lists and the rest of a name the speech to text cut off after a comma
OWNER_FIRST = MEETING_FIRSTS[5]
OWNER_LAST = "Trevlinsk"
OWNER_NAME = " ".join((OWNER_FIRST, OWNER_LAST))
OWNER_NAMESAKE = " ".join((OWNER_FIRST, MEETING_LASTS[3]))
OWNER_WORD_NAME = " ".join((MEETING_FIRSTS[8], WORD_SURNAME))
HEARD_REST = "Pflonzek"

# B-143 (ask 2026-12-17-tcp-bqxi-1, a mixed English and German meeting transcript of a speech to text): a first name
# the speech to text heard as an ordinary English word and two surnames it wrote as German words in lower case
HEARD_WORD_FIRST = "pebble"
HEARD_SURNAME_PHRASES = ("sommer flocke", "wolken pflug")
# ask 2026-12-16-tcp-bqxi-10 (B-143 part 4): two product names of the word lists that are also first names of
# rules/first-names.txt (a programming language of rules/standards.txt, a GPU generation of rules/tech-terms.txt)
PRODUCT_FIRST_NAMES = ("Julia", "Pascal")

# leak analysis 2026-12-22 (tests/test_kb_resource_names.py, tests/test_dataset_lookback.py): the abbreviation of an
# invented partner that no register knows, and the name of a lab server built from it, an event word and Test
LAB_ACRONYM = "QVB"
LAB_SERVER = "-".join((LAB_ACRONYM, "Summit", "Test"))
LAB_SERVER_BLANKS = LAB_SERVER.replace("-", " ")
# security review 2026-12-22, I6 (tests/test_kb_resource_name_variants.py): a host named after the same partner, and
# an invented word of nine letters that no word list knows with a server of a series named after it
LAB_HOST = LAB_ACRONYM.lower() + "web01"
LAB_SERIES_WORD = "Qvelbrook"
LAB_SERIES_SERVER = "-".join((LAB_SERIES_WORD, "Edge", "Front"))

# UX review 2026-12-18, fix 6 (calibration/redteam/wipe/cases_speech.py, tests/test_wipe_speech_1222.py): the shapes a
# speech to text gives a name. Four of the meeting people as a Russian speaker writes them (the first names and the
# invented German surnames in Cyrillic, the n-th of each one person of MEETING_FIRSTS and MEETING_LASTS at the same
# place: 0, 2, 4, 5) and an invented Russian surname with the ending of one
SPEECH_CYRILLIC_FIRSTS = ("Йонас", "Маркус", "Сабина", "Хенрик")
SPEECH_CYRILLIC_LASTS = ("Врелкам", "Квиддель", "Острунд", "Венцмар")
SPEECH_RUSSIAN_SURNAME = "Квжртов"

# the blind second wipe pack of 2026-12-23 (calibration/redteam/wipe/cases_blind.py): invented people, companies,
# places, streets and domains of a pack written without a view of the rules; none of them is registered. Common first
# names (alone they name nobody) with invented surnames, the n-th first name and the n-th surname one person; every
# name is one word per string, so that no capitalised run of two words stands in this file
BLIND_FIRSTS = ("Dieter", "Monika", "Thorsten", "Heike", "Jürgen", "Birgit", "Graham", "Emily", "Trevor", "Hannah",
                "Dmitri", "Oksana", "Sergej", "Murat", "Aylin", "Emre", "Krzysztof", "Agnieszka", "Piotr", "Stefan",
                "Claudia", "Uwe", "Petra", "Holger", "Nicole", "Wolfgang", "Susanne", "Friedrich", "Marieke", "Karin")
# German, English, Slavic, Turkish and Polish shapes, short ones, two with a hyphen, two with a particle and one
# German compound of the list above
BLIND_LASTS = ("Quendelmann", "Zwirbacher", "Dröppke", "Skrawitz", "Uxenhagen", "Flörzinger", "Thrackwell",
               "Pimbleworth", "Quarnsby", "Fexby", "Tvrelkov", "Mlodzenko", "Zhurbakenko", "Zirbekoğlu", "Ürgemtaş",
               "Çölmezer", "Plomczarek", "Brzeklowicz", "Gzybranski", "Zölk", "Vrenk", "Hülstrebe", "Nackwitzer",
               "Obrelmann", "Knyp", "-".join(("Hörbrandt", "Uxel")), "-".join(("Pfennwick", "Dralow")),
               " ".join(("von", "Quetzlow")), " ".join(("van", "der", "Zwelbroek")), COMPOUND_SURNAMES[2])
BLIND_BRANDS = ("Vextora", "Hylmark", "Dornvex", "Quintrabo", "Nelvion", "Braxholm", "Tessovar", "Zumbrik", "Olfrana",
                "Feldrux")
BLIND_COMPANIES = (" ".join((BLIND_BRANDS[0], "Maschinenbau", "GmbH")), " ".join((BLIND_BRANDS[1], "Logistics", "Inc")),
                   " ".join((BLIND_BRANDS[2], "Pharma", "AG")), " ".join((BLIND_BRANDS[3], "Versicherung", "AG")),
                   " ".join((BLIND_BRANDS[4], "Energie", "GmbH", "&", "Co.", "KG")),
                   " ".join((BLIND_BRANDS[5], "Engineering", "Ltd")),
                   " ".join((BLIND_BRANDS[6], "-".join(("IT", "Service")), "GmbH")),
                   " ".join((BLIND_BRANDS[7], "Telekom")), " ".join(("Stadtwerke", BLIND_BRANDS[8])),
                   " ".join((BLIND_BRANDS[9], "Carrier", "Services")))
# the abbreviation a contract text gives a company, by the initials of its first three words
BLIND_ACRONYMS = tuple("".join(w[0] for w in c.split()[:3]).upper() for c in BLIND_COMPANIES)
BLIND_DOMAINS = ("vextora.example", "hylmark.example", "dornvex-pharma.example", "quintrabo.example",
                 "nelvion-energie.example", "braxholm.example", "tessovar.example", "zumbrik.example",
                 "olfrana.example", "feldrux.example")
BLIND_PLACES = ("Krellingen", "Oberzwirl", "Nordquetz", "Hölmstadt", "Pfarnbek", "Drezwice", "Thrackham", "Uxenau")
BLIND_STREETS = ("Fropperstraße", "Zwirlweg", "Jemkenallee", "Ostrapring", "Wüllgasse", "Nebrichdamm")
BLIND_ENGLISH_STREET = " ".join(("Dunmarrow", "Road"))
# Russian people (first name, patronymic, surname and the short form colleagues use), companies, places and a street
BLIND_CYRILLIC_FIRSTS = ("Дмитрий", "Оксана", "Сергей", "Наталья", "Алексей", "Ирина")
BLIND_CYRILLIC_PATRONYMICS = ("Андреевич", "Викторовна", "Николаевич", "Павловна", "Борисович", "Олеговна")
BLIND_CYRILLIC_LASTS = ("Тврелков", "Млодзенко", "Журбакенко", "Гзыбранская", "Хлюпенин", "Вржецкая")
BLIND_CYRILLIC_SHORTS = ("Дима", "Ксюша", "Серёжа", "Наташа", "Лёша", "Ира")
BLIND_CYRILLIC_BRANDS = ("Зумбрик", "Нелвион", "Кварнтех")
BLIND_CYRILLIC_COMPANIES = ("ООО «%s»" % BLIND_CYRILLIC_BRANDS[0],
                            "АО «%s»" % " ".join((BLIND_CYRILLIC_BRANDS[1], "Энерго")),
                            "ООО «%s»" % " ".join((BLIND_CYRILLIC_BRANDS[2], "Сервис")))
BLIND_CYRILLIC_PLACES = ("Зюльбинск", "Кварнево")
BLIND_CYRILLIC_STREET = "Жемкенская"

# the second blind wipe pack of 2026-12-23 (calibration/redteam/wipe/cases_blind2.py): invented people, companies,
# places, streets and domains of a pack whose writer saw neither the rules nor the first blind pack; none of them is
# registered. Common first names (alone they name nobody) with invented surnames, the n-th first name and the n-th
# surname one person; one word per string, so that no capitalised run of two words stands in this file
BLIND2_FIRSTS = ("Gerhard", "Renate", "Florian", "Ingrid", "Bernd", "Jens", "Sanne", "Wiebe", "Oliver", "Charlotte",
                 "Nigel", "Mathieu", "Céline", "Giulia", "Matteo", "Astrid", "Magnus", "Zoltán", "Jiří", "Małgorzata",
                 "Tariq", "Priya", "Ute", "Rainer", "Cornelia", "Rupert", "Konstantin")
# shapes from the south and the north of the german speaking area, dutch, english, french, italian, scandinavian,
# hungarian, czech, polish, arabic and indian looking ones, two short ones, two with a hyphen and one with a particle
BLIND2_LASTS = ("Grümplinger", "Knürzhofer", "Plöbmayr", "Quirnthal", "Vexbrecht", "Drölksen", "Wybbstra", "Tjeppema",
                "Snorbley", "Quaxcombe", "Glimthwaite", "Vrombeau", "Chalquier", "Gnolfetti", "Brulzoni",
                "Skrummqvist", "Tjoxlund", "Bzelőczy", "Hřbolek", "Łużbrowicz", "-".join(("Al", "Zurqabi")),
                "Jhunvalkar", "Zoln", "Kwep", "-".join(("Mörzbach", "Trelk")), "-".join(("Snaddleby", "Wroke")),
                " ".join(("zu", "Plöckenrath")))
BLIND2_BRANDS = ("Korvaxis", "Mildrex", "Uptrakon", "Brevunto", "Glaxmoor", "Quorbis", "Zenthryl", "Hobnarek",
                 "Fyrnlink")
BLIND2_COMPANIES = (" ".join((BLIND2_BRANDS[0], "Antriebstechnik", "GmbH")),
                    " ".join((BLIND2_BRANDS[1], "Foods", "plc")),
                    " ".join((BLIND2_BRANDS[2], "Klinikverbund", "gGmbH")),
                    " ".join((BLIND2_BRANDS[3], "Assicurazioni", "S.p.A.")),
                    " ".join((BLIND2_BRANDS[4], "Retail", "Group", "Ltd")),
                    " ".join((BLIND2_BRANDS[5], "Consulting", "GmbH")),
                    " ".join((BLIND2_BRANDS[6], "Stahlhandel", "KG")),
                    " ".join((BLIND2_BRANDS[7], "s.r.o.")),
                    " ".join((BLIND2_BRANDS[8], "Netz", "GmbH")))
# the abbreviation a contract text gives a company, by the initials of its first three words
BLIND2_ACRONYMS = tuple("".join(w[0] for w in c.split()[:3]).upper() for c in BLIND2_COMPANIES)
BLIND2_DOMAINS = ("korvaxis.example", "mildrex-foods.example", "uptrakon-kliniken.example", "brevunto.example",
                  "glaxmoor.example", "quorbis.example", "zenthryl.example", "hobnarek.example", "fyrnlink.example",
                  "veldakor.example", "trymbeks.example")
BLIND2_PLACES = ("Wörzelbach", "Niederquimm", "Hallvörde", "Pruxton", "Monteflugo", "Zbrovnice")
BLIND2_STREETS = ("Plönkenweg", "Kwirzbrinkstraße", "Trübbelgasse", " ".join(("Drumbley", "Lane")))
# Russian, Ukrainian and Georgian looking people (first name, patronymic, surname), the surnames and the first names
# as a login writes them in Latin letters, companies with their Latin form, places and a street
BLIND2_CYRILLIC_FIRSTS = ("Андрей", "Тамара", "Виктор", "Елена", "Борис")
BLIND2_CYRILLIC_PATRONYMICS = ("Петрович", "Георгиевна", "Сергеевич", "Николаевна", "Олегович")
BLIND2_CYRILLIC_LASTS = ("Бжындарчук", "Квирцхашвили", "Плюмзиков", "Дрыбцова", "Жвалецкий")
BLIND2_CYRILLIC_FIRSTS_LATIN = ("andrey", "tamara", "viktor", "elena", "boris")
BLIND2_CYRILLIC_LASTS_LATIN = ("bzhyndarchuk", "kvirtskhashvili", "plyumzikov", "drybtsova", "zhvaletskiy")
BLIND2_CYRILLIC_BRANDS = ("Вельдакор", "Трымбекс", "Фырнлинк")
BLIND2_CYRILLIC_BRANDS_LATIN = ("veldakor", "trymbeks", "fyrnlink")
BLIND2_CYRILLIC_COMPANIES = ("ООО «%s»" % BLIND2_CYRILLIC_BRANDS[0],
                             "АО «%s»" % " ".join((BLIND2_CYRILLIC_BRANDS[1], "Интеграция")))
BLIND2_CYRILLIC_PLACES = ("Нижнежвальск", "Брымзино")
BLIND2_CYRILLIC_PLACES_LATIN = ("nizhnezhvalsk", "brymzino")
BLIND2_CYRILLIC_STREET = "Жвыркинская"
