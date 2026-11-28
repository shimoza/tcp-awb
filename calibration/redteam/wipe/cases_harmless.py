"""Red team of wipe mode, case module harmless (wipe-learn, 2026-11-28): the harmless text the wipe turned into
tokens, one case per class and next to each class a guard case that plants a name or a phone number in the same
shape and must stay wiped. The classes were found by running invented German and English technical texts through
the intake:

    number-label   a business number in the shape of a national phone number right after the label of another kind
                   of number (Artikelnummer, Kostenstelle, Order number, Part no.) or in a table column under one
    noun-compound  a German compound noun where a rule expects a name: the value of a person label, a lone
                   heading, both halves of "Last, First", an "adjective noun:" line label
    word-lists     German nouns, product words and Russian department words no list carried

Not one of the nine dimensions of harness.DIMENSIONS (their count is fixed by tests/test_redteam_pack.py);
tests/test_wipe_harmless.py runs every case. A case of the harmless side carries no value and must come out
without a token of any class (`tokens` False); a guard case carries values. Every name comes from
tests/fixtures.py; the numbers are invented (555 blocks and round groups), the technical terms are public.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402

FIRST, LAST = fx.PLANTED_PERSON.split()      # an unregistered person
PLANTED_PERSON = fx.PLANTED_PERSON

MARK = "stage two of the invented plan"

PHONE_OFFICE = "030 5550 1234"
PHONE_MOBILE = "0171 5550123"
PHONE_HOTLINE = "0800 5550 199"
PHONE_INTL = "+49 30 5550 1234"


def txt(name, text):
    """A plain or Markdown file with `text`; the marker line proves the carrier was read."""
    def build(inbox):
        p = inbox / name
        p.write_text(text + "\n" + MARK + "\n", encoding="utf-8")
        return p
    return build


def case(cid, cls, carrier, values, keep, build, tokens=None):
    """`cls` is the loss class of the case; `tokens` False asks for an output without any wipe token."""
    c = {"id": cid, "class": cls, "carrier": carrier, "values": list(values), "keep": list(keep), "build": build}
    if tokens is not None:
        c["tokens"] = tokens
    return c


CASES = [
    # ------------------------------------------------------------------ number-label
    case("num-label-de-goods", "number-label", "txt, German goods and cost numbers after their labels", [],
         ["4711 0815 12", "0731 3021 7781", "030 4455 6677", "0151 2345678"],
         txt("stammdaten.txt", "Stammdaten der Lieferung\n\nArtikelnummer 4711 0815 12\nSeriennummer: 0731 3021 7781\n"
             "Kostenstelle 030 4455 6677\nBestellnummer: 0151 2345678\n"), tokens=False),
    case("num-label-de-process", "number-label", "txt, German order, invoice and case numbers in prose", [],
         ["069 1234 5678", "0221 334455", "0171 5550199", "040 123456-78", "0228 4433221", "0341 998877"],
         txt("vorgang.txt", "Auftrag 069 1234 5678 wurde storniert.\nRechnung Nr. 0221 334455 ist offen.\n"
             "Kundennummer 0171 5550199 bleibt bestehen.\nVorgangsnummer 040 123456-78 ist abgeschlossen.\n"
             "Inventarnummer 0228 4433221, Chargennummer 0341 998877.\n"), tokens=False),
    case("num-label-en", "number-label", "txt, English order, part, lot, invoice and stock numbers", [],
         ["0171 5550123", "0221 334455", "089 123 456 78", "030 5550 1999", "0711 223344"],
         txt("orders.txt", "Order number: 0171 5550123\nPart no. 0221 334455, lot 089 123 456 78\n"
             "Invoice 030 5550 1999 is overdue.\nSKU 0711 223344 is out of stock.\n"), tokens=False),
    case("num-label-table-column", "number-label", "md, a table column of article numbers under its header", [],
         ["0151 2345678", "0621 112233", "0911 223344"],
         txt("artikel.md", "| Artikelnummer | Bezeichnung | Menge |\n| --- | --- | --- |\n"
             "| 0151 2345678 | Etikettendrucker | 4 |\n| 0621 112233 | Handscanner | 12 |\n"
             "| 0911 223344 | Netzteil | 30 |\n"), tokens=False),
    case("num-label-before-a-phone", "number-label", "txt, a labelled number and then a phone word with its own number",
         [PHONE_OFFICE, PHONE_HOTLINE], ["4711 0815 12", "030 4455 6677"],
         txt("zeile.txt", "Artikelnummer 4711 0815 12, Telefon %s.\nKostenstelle 030 4455 6677, Hotline %s\n"
             % (PHONE_OFFICE, PHONE_HOTLINE))),
    case("num-guard-phone-cues", "number-label", "txt, phone numbers after phone words and after a plain word",
         [PHONE_OFFICE, PHONE_MOBILE, PHONE_HOTLINE, PHONE_INTL], ["Kundennummer 4711"],
         txt("kontakt.txt", "Telefon %s\nRückruf zur Bestellung unter %s\nHotline %s\n"
             "Kundennummer 4711, erreichbar unter %s\n" % (PHONE_OFFICE, PHONE_MOBILE, PHONE_HOTLINE, PHONE_INTL))),
    case("num-guard-phone-column", "number-label", "md, a phone column next to a number column",
         [PHONE_OFFICE, PHONE_MOBILE], ["0621 112233"],
         txt("liste.md", "| Artikelnummer | Telefon |\n| --- | --- |\n| 0621 112233 | %s |\n| 0621 112234 | %s |\n"
             % (PHONE_OFFICE, PHONE_MOBILE))),
    case("num-guard-label-then-phone-word", "number-label", "txt, a number label followed by a phone word", [PHONE_MOBILE],
         ["Auftrag"],
         txt("rueckfrage.txt", "Rückfragen zum Auftrag bitte per Mobil %s klären.\n" % PHONE_MOBILE)),
    # ------------------------------------------------------------------ noun-compound
    case("noun-label-values", "noun-compound", "txt, systems and units as the values of person labels", [],
         ["Lieferantenportal", "Architekturboard", "Tarifverwaltung", "Versandplanung", "Kennzahlenportal"],
         txt("steckbrief.txt", "Steckbrief\n\nName: Lieferantenportal\nAutor: Architekturboard\n"
             "Erstellt von: Tarifverwaltung\nVerantwortlich: Versandplanung\nAnsprechpartner: Kennzahlenportal\n"),
         tokens=False),
    case("noun-heading-lone", "noun-compound", "md, lone compound nouns as headings", [],
         ["Mengenübersicht", "Schichtplanung", "Auftragseingang", "Datenablage"],
         txt("gliederung.md", "## Mengenübersicht\n\nVerfügbarkeit: hoch.\n\n## Schichtplanung\n\nDrei Server.\n\n"
             "## Auftragseingang\n\nMontags.\n\n## Datenablage\n\nZwei Datenbanken.\n"), tokens=False),
    case("noun-pair-prose", "noun-compound", "txt, two compound nouns around a comma in German prose", [],
         ["Lagerleitstand, Schichtführung", "Rechnungsprüfung, Kundenablage"],
         txt("betrieb.txt", "Für Rückfragen stehen Lagerleitstand, Schichtführung bereit.\n"
             "Themen heute sind Rechnungsprüfung, Kundenablage und danach der Umzug.\n"), tokens=False),
    case("noun-line-label", "noun-compound", "txt, an adjective and a compound noun as a line label before prose", [],
         ["Technische Bestandsführung", "Fachliche Mengenübersicht"],
         txt("eckdaten.txt", "Technische Bestandsführung: Der Proxy steht vor dem Cluster, die Sicherung läuft nachts.\n"
             "Fachliche Mengenübersicht: Das Wartungsfenster liegt am Sonntag, der Betrieb läuft in Schichten.\n"),
         tokens=False),
    case("noun-guard-label-person", "noun-compound", "txt, a lone surname and a full name under person labels",
         [LAST, PLANTED_PERSON], ["Lieferantenportal"],
         txt("autor.txt", "Name: Lieferantenportal\nAutor: %s\nAnsprechpartner: %s\n" % (LAST, PLANTED_PERSON))),
    case("noun-guard-heading-person", "noun-compound", "md, a lone surname as a heading", [LAST], ["Schichtplanung"],
         txt("folien.md", "## Schichtplanung\n\nHoch.\n\n## %s\n\nOffene Punkte.\n" % LAST)),
    case("noun-guard-pair-person", "noun-compound", "txt, Last, First of a person in prose", [LAST, FIRST], ["Lagerleitstand"],
         txt("liste.txt", "Der Lagerleitstand meldet: zuständig ist %s, %s.\n" % (LAST, FIRST))),
    case("noun-guard-compound-surname", "noun-compound", "txt, surnames and a place in the shape of a compound",
         list(fx.COMPOUND_SURNAMES) + [fx.COMPOUND_PLACE], ["Lieferantenportal"],
         txt("zustaendig.txt", "Name: Lieferantenportal\nAutor: %s\nProjektleiter: %s\nGeprüft von: %s\n\n## %s\n"
             % (fx.COMPOUND_SURNAMES + (fx.COMPOUND_PLACE,)))),
    # ------------------------------------------------------------------ word-lists
    case("words-german-nouns", "word-lists", "md, German nouns in a heading, a table cell and a place label", [],
         ["Inventar", "Team Tarif", "Serverraum", "Eckdaten"],
         txt("inventar.md", "## Inventar\n\n| Name | Typ | Owner |\n| --- | --- | --- |\n"
             "| Tarifrechner | FunctionGraph | Team Tarif |\n\nOrt: Serverraum\n\n"
             "Technische Eckdaten: Der Proxy steht vor dem Cluster, die Sicherung läuft nachts.\n"), tokens=False),
    case("words-product-terms", "word-lists", "txt, product words inside runs of technical words", [],
         ["Kernel Samepage Merging", "Tomcat Catalina", "PgBouncer"],
         txt("tuning.txt", "Kernel Samepage Merging stays off.\nStarting Tomcat Catalina on port 8080.\n"
             "PostgreSQL 15 on RDS with PgBouncer in front.\n"), tokens=False),
    case("words-russian-departments", "word-lists", "txt, Russian departments in the genitive", [],
         ["Отдел Закупок", "Служба Эксплуатации"],
         txt("protokol.txt", "Решения:\n- Отдел Закупок согласует лицензии. Служба Эксплуатации готовит регламент.\n"),
         tokens=False),
]
