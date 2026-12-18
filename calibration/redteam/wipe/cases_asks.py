"""Red team of wipe mode, case module asks (the sweep of 2026-12-05): the shapes behind the development asks of
2026-11-29 to 2026-12-02 about names an import left in a meeting transcript or in meeting notes, rebuilt with invented
names. A colleague named in a sentence by a speaker (a first name of the list and one no list holds), the IT service
company of a customer in the spellings a speech recognition gave it, a hotel with its brand, a server with an
internal domain that reads like a short form of the customer, the name over a block of action items, a speaker who
says his name and the rest of a name a speech to text cut off after a comma (dev ask 2026-12-14-tcp-bqxi-2); and the
sentences around them that name nobody and must stay.

Not one of the nine dimensions of harness.DIMENSIONS (their count is fixed by tests/test_redteam_pack.py): `awb clean
measure` and the gate of `awb wipe-learn` read every cases_*.py of this folder, this one too. Every name comes from
tests/fixtures.py, written here by reference; hosts end in .local or .example. Nothing here is real.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402

N = {}
for i, key in enumerate("JAMLSHKFVR"):
    N[key] = fx.MEETING_FIRSTS[i]
    N[key + "L"] = fx.MEETING_LASTS[i]
N["U1"], N["U2"] = fx.UNLISTED_FIRSTS
for key, brand in zip(("OX", "PZ", "TD", "GB"), fx.MEETING_BRANDS):
    N[key], N[key.lower()] = brand, brand.lower()
N["P1"], N["P2"] = fx.MEETING_PLACES
N["H1"], N["H2"], N["H3"], N["H4"] = fx.SERVICE_BRAND_HEARD
N["DOM"] = fx.INTERNAL_DOMAIN_LABEL
N["HOST"] = fx.INTERNAL_HOST
N["ACCOUNT"] = fx.WINDOWS_ACCOUNT
N["PRODUCT"] = fx.INVENTED_PRODUCT
N["REST"] = fx.HEARD_REST
N["RU"] = fx.CYRILLIC_PERSON.split()[1]
N["W"] = fx.HEARD_WORD_FIRST
N["S1"], N["S2"] = fx.HEARD_SURNAME_PHRASES
N["PF1"], N["PF2"] = fx.PRODUCT_FIRST_NAMES

MARK = "stage two of the invented plan"
TALK = ("Besprechung zur Migration, Transkript der Aufnahme. Wir haben die Server und das Netz besprochen und dann "
        "die Kosten.\n\nSPEAKER 1: Wie ist der Stand bei der Firewall und beim Backup, läuft das alles durch?\n")
END = ("\nSPEAKER 1: Gut, das Backup läuft durch und die Firewall ist noch nicht fertig, das klären wir mit dem "
       "Kunden in der nächsten Woche.\n")
TALK_EN = ("Migration meeting, transcript of the recording. We talked about the servers and the network and then "
           "about the cost.\n\nSPEAKER 1: What is the state of the firewall and of the backup, does it all run?\n")
END_EN = ("\nSPEAKER 1: Good, the backup runs and the firewall is not done yet, we clear that with the customer "
          "next week.\n")
NOTES = ("# Besprechungsnotizen Migration\n\nDer Kunde betreibt zwei Standorte mit je einem Serverraum und möchte in "
         "die Cloud wechseln. Die Server sind alt und die Lizenzen laufen aus. Das Zielbild sieht eine VPC mit drei "
         "Subnetzen vor und nicht mehr.\n\n## Action Items\n\n")


def txt(name, text):
    def build(inbox):
        p = inbox / name
        p.write_text(text.format(**N) + "\n" + MARK + "\n", encoding="utf-8")
        return p
    return build


def de(cid, carrier, line, values, keep=()):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
            "keep": ["Backup", "Firewall", "Kunden"] + [k.format(**N) for k in keep], "build": txt("transkript.txt", TALK + line + END)}


def en(cid, carrier, line, values, keep=()):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
            "keep": ["backup", "firewall", "customer"] + [k.format(**N) for k in keep], "build": txt("transcript.txt", TALK_EN + line + END_EN)}


REQ = ("# Anforderungsliste\n\n| Nr. | Anforderung | Beschreibung | Priorität |\n| --- | --- | --- | --- |\n"
       "| 5.1 | Verfügbarkeit | Das System muss hoch verfügbar sein. | Muss |\n")


def req(cid, carrier, rows, values, keep=()):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
            "keep": ["Anforderungsliste", "Verfügbarkeit"] + [k.format(**N) for k in keep],
            "build": txt("anforderungen.md", REQ + rows)}


def notes(cid, carrier, text, values, keep=()):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
            "keep": ["Action Items", "Besprechungsnotizen"] + list(keep), "build": txt("notizen.md", NOTES + text)}


CASES = [
    # ------------------------------------------------------------------ a colleague named in a sentence
    de("ask-kollege-listed", "a listed first name after Kollege", "ME: Das hat bei uns der Kollege {H} aufgebaut.",
       ["{H}"]),
    de("ask-vom-kollegen", "a listed first name after a noun that opens the sentence",
       "ME: Vom Kollegen {H} kam dazu noch nichts.", ["{H}"]),
    de("ask-laut", "a listed first name after Laut", "ME: Laut {L} ist das Zertifikat abgelaufen.", ["{L}"],
       ["Zertifikat"]),
    de("ask-before-article", "a listed first name before an article",
       "ME: Dann gibt {R} den Schlüssel an das Team weiter.", ["{R}"], ["Schlüssel"]),
    de("ask-unlisted-kollege", "an unlisted first name after mein Kollege",
       "ME: Mein Kollege {U1} hat das damals eingerichtet.", ["{U1}"]),
    de("ask-unlisted-kollegin", "an unlisted first name after die Kollegin",
       "ME: Die Kollegin {U2} ist dafür zuständig.", ["{U2}"]),
    de("ask-unlisted-chef", "an unlisted first name in apposition to unser Chef",
       "ME: Das entscheidet am Ende unser Chef, der {U2}.", ["{U2}"]),
    de("ask-unlisted-contact", "an unlisted first name as the contact", "ME: Ansprechpartner ist bei uns {U1}.",
       ["{U1}"], ["Ansprechpartner"]),
    de("ask-unlisted-phone", "an unlisted first name after mit, before telefoniert",
       "ME: Ich habe gestern mit {U1} telefoniert, der schickt die Liste.", ["{U1}"], ["Liste"]),
    de("ask-unlisted-relative", "an unlisted first name before a relative clause",
       "ME: Das macht bei uns {U1}, der ist seit Jahren dabei.", ["{U1}"]),
    de("ask-unlisted-invite", "an unlisted first name to be invited", "ME: Da müsste man den {U1} mal einladen.",
       ["{U1}"]),
    de("ask-unlisted-carried", "an unlisted first name one sentence gives away and another does not",
       "ME: Ich habe mit {U1} gesprochen.\nSPEAKER 2: Gut.\nME: Das ist dann eher ein Thema für {U1}.", ["{U1}"],
       ["Thema"]),
    de("ask-unlisted-preposition-only", "an unlisted first name that stands only after a preposition",
       "ME: Das ist dann eher ein Thema für {U1}.", ["{U1}"], ["Thema"]),
    en("ask-en-colleague", "an unlisted first name after my colleague",
       "ME: My colleague {U1} set that up last year.", ["{U1}"]),
    en("ask-en-talked-to", "an unlisted first name after talked to",
       "ME: I talked to {U1} yesterday, he sends the list.", ["{U1}"]),
    en("ask-en-possessive", "an unlisted first name with a possessive before a thing",
       "ME: That is {U1}'s script, nobody else knows it.", ["{U1}"], ["script"]),
    # ------------------------------------------------------------------ meeting notes
    notes("ask-name-over-list", "a full name of two unlisted words over a block of a list, no marks",
          "{U1} {ML}\n- Firewall-Regeln prüfen\n- VPN testen\n\nNetzwerk\n- Backup prüfen\n", ["{U1}", "{ML}"],
          ["Firewall-Regeln", "VPN", "Netzwerk"]),
    notes("ask-name-heading", "a full name as the heading of a block of action items",
          "### {J} {JL}\n\n- Firewall-Regeln prüfen\n- VPN testen\n\n### {K} {KL}\n\n- Backup prüfen\n",
          ["{J}", "{JL}", "{K}", "{KL}"], ["Firewall-Regeln", "VPN"]),
    # ------------------------------------------------------------------ a company before IT
    de("ask-company-it", "an unregistered company before IT, with a hyphen and with a blank",
       "ME: Das hat früher die {PZ}-IT gemacht.\nSPEAKER 2: Ja, die {PZ} IT hat den Server aufgebaut.", ["{PZ}"],
       ["Server"]),
    de("ask-company-it-heard", "the same company in five spellings of a speech recognition",
       "ME: Früher hat das die {H1} IT gemacht.\nSPEAKER 2: Die {H2}-IT hat den Server aufgebaut.\nME: Ja, {H3} IT, "
       "genau, und die {H4} IT hat auch die Firewall, also {pz} it.", ["{H1}", "{H2}", "{H3}", "{H4}", "{pz}"],
       ["Server"]),
    de("ask-it-words-stay", "words before IT that are no company",
       "ME: Das macht bei uns die Konzern-IT, die Schatten-IT ist ein Problem und die Gruppen-IT hilft.", [],
       ["Konzern-IT", "Schatten-IT", "Gruppen-IT"]),
    # ------------------------------------------------------------------ a hotel, a site, an internal domain
    de("ask-hotel", "a hotel by its name and a hotel with its brand and its town",
       "ME: Wir übernachten im Hotel {GB} am Bahnhof.\nME: Die anderen sind im {TD} Hotel in {P1} untergebracht.",
       ["{GB}", "{TD}", "{P1}"], ["Hotel", "Bahnhof"]),
    de("ask-internal-domain", "a server with an internal domain and a Windows account of it",
       "ME: Der tägliche Dump geht auf {HOST} als Backup-Ziel.\nME: Der Dienst läuft als {ACCOUNT}.", ["{DOM}"],
       ["Dump", "srv-bkp01", "svc_backup"]),
    de("ask-products-stay", "a product in the sentences that give a person away",
       "ME: Wie ist das bei {PRODUCT}, geht das dort auch so?\nME: {PRODUCT} macht das automatisch.\nME: Dafür "
       "nehmen wir {PRODUCT} und das Monitoring läuft über Grafana.", [], ["{PRODUCT}".format(**N), "Grafana"]),
    # ------------------------------------------------------------------ a misheard name (dev ask 2026-12-14-tcp-bqxi-2)
    de("ask-intro-ich-bin", "a speaker says his name: an unlisted first name and a misheard surname after ich bin",
       "SPEAKER 2: Hallo zusammen, ich bin {U1} {REST}, ich mache bei uns das Netz.", ["{U1}", "{REST}"], ["Netz"]),
    de("ask-intro-mein-name", "a speaker says his name after mein Name ist: an unlisted first name and a misheard "
       "surname", "SPEAKER 2: Guten Morgen, mein Name ist {U2} {REST} und ich bin neu im Team.", ["{U2}", "{REST}"],
       ["Team"]),
    en("ask-intro-my-name", "a speaker says his name after my name is: an unlisted first name and a misheard surname",
       "SPEAKER 2: Hello, my name is {U2} {REST}, I run the network.", ["{U2}", "{REST}"], ["network"]),
    de("ask-intro-roles-stay", "ich bin before a role, a product role and a time of day: no name",
       "ME: Ich bin Architekt, ich bin Product Owner für das Backup und ich bin Montag Vormittag im Büro.", [],
       ["Architekt", "Product Owner", "Montag Vormittag"]),
    de("ask-rest-after-comma", "the rest of a name the speech to text cut off after a comma, before dass",
       "ME: Das habe ich mit {J} {JL}, {REST}, dass es geht, abgestimmt.", ["{JL}", "{REST}"]),
    de("ask-rest-end-of-sentence", "the rest of a name after a comma at the end of a sentence",
       "ME: Das Angebot schickt {A} {AL}, {REST}.\nSPEAKER 2: Gut, danke.", ["{AL}", "{REST}"]),
    de("ask-rest-words-stay", "words of the lists after a person and a comma: no rest of a name",
       "ME: Das habe ich mit {J} {JL}, Grafana, Terraform und dem Kunden abgestimmt.", ["{JL}"],
       ["Grafana", "Terraform"]),
    # ------------------------------------------------------------------ names a transcript left (ask 2026-12-17-tcp-bqxi-1)
    en("ask-cue-last-name", "a surname after my last name is, with the first name of its sentence",
       "SPEAKER 2: Hello, I am {U1}, my last name is {REST}, I run the network.", ["{U1}", "{REST}"], ["network"]),
    de("ask-cue-nachname", "a surname after mein Nachname ist and after Nachname",
       "SPEAKER 2: Mein Nachname ist {REST}.\nSPEAKER 1: Nachname {RU}, das schreibt man anders.", ["{REST}", "{RU}"]),
    de("ask-cue-surname-words-stay", "a word of the lists after the cue of a surname",
       "ME: im Formular ist der Nachname ein Pflichtfeld, sagt der Kunde.", [], ["Nachname", "Pflichtfeld"]),
    en("ask-cue-surname-en-words-stay", "my last name is before a word of the lists",
       "ME: My last name is not important here, the backup is.", [], ["last name", "important"]),
    en("ask-cue-company", "a company of two words after I work at",
       "SPEAKER 2: I work at {OX} {TD} and we run the network.", ["{OX}", "{TD}"], ["network"]),
    de("ask-cue-company-de", "a company after ich arbeite bei and after I am with",
       "SPEAKER 2: Ich arbeite bei {PZ} und mache das Netz.\nSPEAKER 3: I am with {GB} since May.", ["{PZ}", "{GB}"],
       ["Netz"]),
    en("ask-cue-company-words-stay", "I am with before a pronoun", "ME: I am with you on that, the backup stays.", [],
       ["with you"]),
    de("ask-cue-company-de-words-stay", "ich arbeite bei before an article and a word of the lists",
       "ME: Ich arbeite bei der Migration mit, das Netz macht der Kunde.", [], ["Migration", "Netz"]),
    en("ask-addressed-word", "a first name heard as an ordinary word in four places of address",
       "SPEAKER 2: Thanks, {W}. I will check the backup.\nSPEAKER 1: Hi {W}, the firewall is done.\nSPEAKER 2: {W}, "
       "can you send the list?\nSPEAKER 1: Is that fine for you, {W}?", ["{W}"], ["list"]),
    de("ask-addressed-word-de", "a first name heard as an ordinary word in three German places of address",
       "SPEAKER 2: Danke {W}, dann teste ich das.\nSPEAKER 1: {W}, kannst du die Liste schicken?\nSPEAKER 2: Passt "
       "das für dich, {W}?", ["{W}"], ["Liste"]),
    en("ask-addressed-word-twice-stays", "the same word in two places of address only",
       "SPEAKER 2: Thanks, {W}. I will check the backup.\nSPEAKER 1: Hi {W}, the firewall is done.", [], ["{W}"]),
    en("ask-addressed-word-elsewhere-stays", "the word in three places of address and once as a word of a sentence",
       "SPEAKER 2: Thanks, {W}.\nSPEAKER 1: Hi {W}, it is done.\nSPEAKER 2: {W}, can you send it?\nSPEAKER 1: "
       "We found a {W} in the cable duct.", [], ["{W}"]),
    de("ask-herr-words", "a surname a speech to text wrote as two words in lower case after Herr",
       "ME: Das hat Herr {S1} gesagt.\nSPEAKER 2: Ja, Herr {S1}, danke.", ["{S1}"], ["gesagt"]),
    de("ask-frau-words", "a surname a speech to text wrote as two words in lower case after Frau",
       "ME: Das macht Frau {S2}, die kennt das Netz.", ["{S2}"], ["Netz"]),
    de("ask-herr-frau-words-stay", "Frau after an article and a possessive",
       "ME: die Frau von nebenan hat angerufen und meine Frau kommt mit.", [], ["von nebenan", "kommt mit"]),
    de("ask-herr-frau-sentence-stays", "Herr and Frau as words of a sentence",
       "ME: Frau ist krank, Herr im Haus.", [], ["ist krank", "im Haus"]),
    # ------------------------------------------------------------------ ordinary words a transcript lost (ask 2026-12-17-tcp-bqxi-1)
    de("ask-words-authenticator", "the authenticator app of a vendor and alone",
       "ME: Die Authenticator App, also der Microsoft Authenticator, geht nicht.", [], ["Authenticator"]),
    de("ask-words-otp-apps", "three authenticator apps in a list",
       "ME: FreeOTP oder Google Authenticator oder Authy, das ist egal.", [], ["FreeOTP", "Authenticator", "Authy"]),
    de("ask-words-meeting-tools-stay", "the meeting tools as before",
       "ME: Wir starten im Teams Call, nicht im Zoom Meeting, der Webex-Link geht nicht.", [], ["Teams", "Zoom", "Webex"]),
    de("ask-words-person-next-to-app", "a person next to an authenticator app",
       "ME: Herr {VL} nutzt den Microsoft Authenticator.", ["{VL}"], ["Authenticator"]),
    de("ask-words-umlaut-case-forms", "nouns of the list with an umlaut in the dative plural and the genitive",
       "ME: Mit den Endgeräten gibt es Probleme, wegen des Gebäudes auch.", [], ["Endgeräten", "Gebäudes"]),
    de("ask-words-compound-case-forms", "compounds of two words of the list in a case form",
       "ME: Bei den Netzwerkabläufen hakt es, wegen des Netzwerkabgleichs.", [], ["Netzwerkabläufen",
                                                                                 "Netzwerkabgleichs"]),
    de("ask-words-case-forms-stay", "nouns of the list without an umlaut in a case form, as before",
       "ME: Mit den Servern und wegen des Netzes gibt es Probleme.", [], ["Servern", "Netzes"]),
    de("ask-words-umlaut-surname-goes", "a surname with an umlaut and its genitive",
       "ME: Das ist mit Herrn {VL} abgestimmt, {VL}s Team prüft das.", ["{VL}"], ["abgestimmt"]),
    de("ask-words-platform-telecom", "the platform name as a speech to text heard its middle part",
       "ME: Das läuft auf der Open Telecom Cloud, sagt der Kunde.", [], ["Telecom"]),
    de("ask-words-platform-publik", "the platform name as a speech to text heard its last part",
       "ME: Das Backup liegt auf T Cloud Publik in der Region.", [], ["Publik"]),
    de("ask-words-platform-person-goes", "a person next to the platform name",
       "ME: Herr {VL} von der T Cloud Public kommt auch.", ["{VL}"], ["Public"]),
    de("ask-words-platform-part-alone-goes", "a heard part of the platform name after a title, alone",
       "ME: Frau Publik hat das gebaut.", ["Publik"]),
    # ------------------------------------------------------------------ one person under one token (ask 2026-12-17-tcp-bqxi-1)
    dict(de("ask-token-genitive", "a surname as a label line, with a genitive s and after Herr",
            "{KL}\nSPEAKER 2: Ja, genau, das machen wir so.\nSPEAKER 3: Ja, {KL}s Plan ist gut, Herr {KL}.", ["{KL}"]),
         expect={N["KL"]: "person"}),
    dict(de("ask-token-label-line", "a speaker label line before the turns of another speaker with the same first name",
            "{A} {AL}\n{A} {VL}: Hallo zusammen, wir starten.\n{A} {VL}: Ja, genau, das machen wir so.",
            ["{AL}", "{VL}"]), expect={N["AL"]: "person", N["VL"]: "person"}),
    de("ask-token-surname-alone-stays", "a surname alone after its full name as a label",
       "{J} {JL}  0:01\nHallo zusammen.\n\n{J} {JL}  0:05\nJa, {JL} hat recht.", ["{J}", "{JL}"]),
    de("ask-token-first-name-stays", "a first name alone after its full name",
       "ME: Das hat {A} {AL} gebaut.\nSPEAKER 2: Danke, {A}.", ["{A}", "{AL}"]),
    # ------------------------------------------------------------------ a term of a requirements list (ask 2026-12-16-tcp-bqxi-10)
    req("ask-req-product-first-name-cell", "a product of the lists named like a person in a cell after 5.3",
        "| 5.3 | {PF1} | Rechenkerne für die Simulation. | Muss |\n", [], ["{PF1}"]),
    req("ask-req-product-first-name-line", "a product of the lists named like a person in a line after 5.12",
        "\n5.12 {PF2}: GPU-Generation der Rechenknoten.\n", [], ["{PF2}"]),
    req("ask-req-first-name-cell-goes", "a first name that is no product in a cell after 5.3",
        "| 5.3 | {V} | Ansprechpartnerin für die Simulation. | Muss |\n", ["{V}"], ["Ansprechpartnerin"]),
    req("ask-req-product-first-name-plain-number-goes", "a product first name in a cell after a plain number",
        "| 3 | {PF1} | Projektleiterin | intern |\n", ["{PF1}"], ["Projektleiterin"]),
]

from calibration.redteam.wipe import cases_transcripts  # noqa: E402

CASES += cases_transcripts.MORE
