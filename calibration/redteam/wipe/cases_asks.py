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
            "keep": ["Backup", "Firewall", "Kunden"] + list(keep), "build": txt("transkript.txt", TALK + line + END)}


def en(cid, carrier, line, values, keep=()):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
            "keep": ["backup", "firewall", "customer"] + list(keep), "build": txt("transcript.txt", TALK_EN + line + END_EN)}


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
]

from calibration.redteam.wipe import cases_transcripts  # noqa: E402

CASES += cases_transcripts.MORE
