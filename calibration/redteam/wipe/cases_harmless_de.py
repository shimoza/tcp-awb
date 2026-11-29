"""Red team of wipe mode, case module harmless_de (D-W1, 2026-11-29): the loss classes that section 6 of the
wipe-learn analysis left open and that the local German word list (awb/dewords.py, never committed) closes, with a
guard case next to each that plants a name in the same place and must stay wiped.

    words-de-local  a German noun that is neither in rules/known-words-de.txt nor a compound of its parts
                    (Tresor, Kantine, Pförtner, Verteiler) or a compound whose parts only the local list knows
                    (Leitwarte, Schaltschrank, Werkbank)
    place-ordinary  a place label with ordinary words after it (Ort: Serverraum Dachboden)

Not one of the nine dimensions and not run by tests/test_wipe_harmless.py: its harmless cases come out clean only
where the local list is built, so the measure runs it with AWB_DE_WORDS set and unset (the guard cases must be
clean in both). A common surname that is also a noun (Keller) is kept out of the list by the builder itself; its
place here is taken by an invented surname of tests/fixtures.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402

FIRST, LAST = fx.PLANTED_PERSON.split()      # an unregistered person
PLANTED_PERSON = fx.PLANTED_PERSON

MARK = "stage two of the invented plan"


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
    case("de-local-nouns", "words-de-local", "md, German nouns outside the hand list as headings, cells and labels", [],
         ["Tresor", "Kantine", "Pförtner", "Verteiler"],
         txt("gebaeude.md", "## Tresor\n\nDer Schlüssel liegt im Wandfach.\n\n## Kantine\n\n| Raum | Zugang | Owner |\n"
             "| --- | --- | --- |\n| Leitwarte | Pförtner | Team Verteiler |\n\n"
             "Hinweis: Der Proxy steht vor dem Cluster, die Sicherung läuft nachts.\n"), tokens=False),
    case("de-local-compounds", "words-de-local", "txt, compounds of parts only the local list knows, under labels",
         [], ["Leitwarte", "Schaltschrank", "Werkbank"],
         txt("technik.txt", "Name: Leitwarte\nAutor: Schaltschrank\nAnsprechpartner: Werkbank\n\n"
             "Der Proxy steht vor dem Cluster, die Sicherung läuft nachts.\n"), tokens=False),
    case("de-local-guard-person", "words-de-local", "md, a person under a label next to the same nouns",
         [LAST, PLANTED_PERSON], ["Tresor", "Kantine"],
         txt("zustaendig.md", "## Tresor\n\nVerantwortlich: %s\n\n## Kantine\n\nAutor: %s\n" % (PLANTED_PERSON, LAST))),
    case("place-ordinary-words", "place-ordinary", "txt, a place label with ordinary words", [],
         ["Serverraum Dachboden", "Leitwarte"],
         txt("standort.txt", "Ort: Serverraum Dachboden\nStandort: Leitwarte\n\n"
             "Der Proxy steht vor dem Cluster, die Sicherung läuft nachts.\n"), tokens=False),
    case("place-ordinary-guard-surname", "place-ordinary", "txt, a place label with a room and a surname after it",
         [LAST], ["Serverraum"],
         txt("raum.txt", "Ort: Serverraum %s\n\nDer Proxy steht vor dem Cluster.\n" % LAST)),
]
