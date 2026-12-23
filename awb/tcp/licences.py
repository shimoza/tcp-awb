"""The licence check of `awb migrate licences`: Windows Server, SQL Server, Red Hat, SUSE and Oracle per machine.

For each product: is the licence part of the TCP price, may the customer bring his own on shared machines or only on a
dedicated host, what does he have to show. An answer stands on facts of the knowledge base alone. Each is written next
to the words its fact must still carry, read when the command runs: when the fact is gone or says something else the
answer is "open" and becomes a question. What no fact carries is a question to the customer or the vendor, never an
answer.

What the customer says about his licences comes from a column of the inventory ("own licences with Software Assurance"),
the software (SQL Server, Oracle Database) too: an RVTools export knows neither, unless he adds them as attributes.
The estimate asks `decision` which price row a machine takes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from awb.tcp.rvtools import Facts

DISCLAIMER = ("This is a technical reading of the service description and the documentation. It is no legal advice: "
              "the licence terms of the vendor and the customer's own contract decide.")
YES, NO, OPEN = "yes", "no", "open"


@dataclass(frozen=True)
class Answer:
    word: str
    text: str = ""
    needs: tuple[tuple[str, str], ...] = ()        # (fact id, the words it must carry)

    def read(self, facts: Facts) -> tuple[str, str]:
        """The answer with its ids, or open when a fact no longer carries it."""
        if self.word == OPEN or not all(facts.says(i, words) for i, words in self.needs):
            return OPEN, "no fact carries it"
        return self.word, "%s [%s]" % (self.text, facts.cite(*(i for i, _ in self.needs)))


@dataclass(frozen=True)
class Product:
    name: str
    vendor: str
    in_price: Answer
    shared: Answer          # own licence on a shared ECS
    dedicated: Answer       # own licence on a dedicated host
    proof: Answer
    questions: tuple[str, ...]


def _tier(words: str) -> Answer:
    return Answer(YES, "the price of an ECS flavor has a row for it", (("KB-WFB7", words),))


_NOTHING = Answer(OPEN)
_SOCKETS = Answer(YES, "he confirms with the vendor first that the licence may be used on a dedicated host; for a licence "
                  "counted by sockets or physical cores the console shows both numbers of the host",
                  (("KB-VW7J", r"confirm with the licence provider first"), ("KB-VW7J", r"counted by physical sockets")))
_LINUX_OWN = r"%s.{0,80}as the OSs that support BYOL"
_MAKER = ("KB-SOBG", r"where the software manufacturer permits it")
_MS_HOST = "only a physical or dedicated host may run it"


def _linux(name: str, vendor: str, tier: str, guide: str | None) -> Product:
    own = Answer(YES, "if the vendor's terms permit it", ((("KB-WSHM", _LINUX_OWN % guide), _MAKER))) if guide \
        else _NOTHING
    return Product(name, vendor, _tier(tier), own, own, _NOTHING, (
        "%s: do the terms of the subscription allow its use at a cloud provider and what does the customer have to show?"
        % vendor,))


PRODUCTS = {p.name: p for p in (
    Product("Windows Server", "Microsoft", _tier(r"\bWindows\b"),
            Answer(NO, _MS_HOST, (("KB-SOBG", r"Windows Server and Microsoft SQL Server licences to Physical and "
                                              r"Dedicated Hosts"),)),
            Answer(YES, "on a physical or dedicated host",
                   (("KB-SOBG", r"Physical and Dedicated Hosts"),
                    ("KB-6VVI", r"Windows Server and SQL Server licenses .{0,40}may be used"))),
            _SOCKETS, ("Microsoft: which own licences may run on a dedicated host of a provider (edition, purchase date, "
                       "Software Assurance) and which proof does the customer need?",)),
    Product("SQL Server", "Microsoft",
            Answer(NO, "no ECS price row holds it, the licence is included in the managed RDS for SQL Server only",
                   (("KB-WFB7", r"carried a SQL Server line"), ("KB-752O", r"RDS for SQL Server with the licence included"))),
            Answer(NO, _MS_HOST, (("KB-SOBG", r"may not run on a shared ECS"),)),
            Answer(YES, "on a physical or dedicated host", (("KB-752O", r"own licence on a Dedicated Host"),
                                                           ("KB-6VVI", r"SQL Server licenses .{0,40}may be used"))),
            _SOCKETS, ("Microsoft: does the edition with its Software Assurance cover a dedicated host of a provider, and "
                       "how are its cores counted?",)),
    _linux("Red Hat Enterprise Linux", "Red Hat", r"RedHat Linux", "Red Hat Enterprise Linux"),
    _linux("SUSE Linux Enterprise", "SUSE", r"SUSE Linux", "SUSE Linux Enterprise Server"),
    _linux("SUSE for SAP", "SUSE", r"SUSE for SAP", None),
    _linux("Oracle Linux", "Oracle", r"Oracle Linux", "Oracle Enterprise Linux"),
    Product("Oracle Database", "Oracle",
            Answer(NO, "the ECS price rows know operating systems only, on the Oracle-optimized servers and in the "
                       "managed services the customer brings the licence",
                   (("KB-WFB7", r"six operating system tiers"), ("KB-U7RP", r"own license \(BYOL\) only"),
                    ("KB-7C3L", r"always provides the licence for an Oracle DBMS"))),
            _NOTHING, _NOTHING, _NOTHING,
            ("Oracle: may the database run on a shared ECS or a dedicated host and how are the cores counted there?",
             "Customer: which edition is it? The Oracle-optimized servers of TCP take the Enterprise Edition only.")),
)}

TIER_PRODUCT = {"windows": "Windows Server", "red hat": "Red Hat Enterprise Linux", "suse linux": "SUSE Linux Enterprise",
                "suse for sap": "SUSE for SAP", "oracle linux": "Oracle Linux"}

# --------------------------------------------------------------------------- one machine

IN_PRICE, OWN, OWN_HOST, UNDECIDED, NO_LICENCE = "in the price", "own", "own, dedicated host only", "open", ""
_OWN_RE = re.compile(r"\b(own|byol|byos|bring|software assurance|eigene\w*)\b", re.I)
_PRICE_RE = re.compile(r"\b(from the (provider|platform)|provider'?s|platform licen[cs]e|included|in the price|"
                       r"vom anbieter|inklusive)\b", re.I)
_NOT_RE = re.compile(r"\b(no|not|non|none|without|unclear|unknown|kein\w*|nicht|ohne|unklar)\b|\?", re.I)


def statement(text: str) -> str:
    """What the customer says about the machine's licences: OWN, IN_PRICE or UNDECIDED. Anything mixed or negated is
    undecided and is asked."""
    own, price = bool(_OWN_RE.search(text or "")), bool(_PRICE_RE.search(text or ""))
    if own == price or _NOT_RE.search(text):
        return UNDECIDED
    return OWN if own else IN_PRICE


def decision(row: dict, tier: str) -> str:
    """How the estimate takes the OS licence of a machine whose OS falls under `tier` of the price records."""
    if tier not in TIER_PRODUCT:
        return NO_LICENCE
    text = row.get("licence") or ""
    said = statement(text)
    if said == OWN and databases(row) and not _OS_RE.search(text):
        said = UNDECIDED                # his licence may be the one of the database: he is asked
    return OWN_HOST if said == OWN and tier == "windows" else said


_OS_RE = re.compile(r"windows|red ?hat|rhel|suse|sles|linux|operating system|betriebssystem|\bos\b", re.I)


def databases(row: dict) -> list[str]:
    software = (row.get("software") or "").lower()
    return (["SQL Server"] if re.search(r"\b(ms ?sql|sql ?server)\b", software) else []) + \
        (["Oracle Database"] if "oracle" in software and "linux" not in software else [])


def products(row: dict, tier: str) -> list[str]:
    out = [TIER_PRODUCT[tier]] if tier in TIER_PRODUCT else []
    if tier == "windows" and "server" not in (row.get("os") or "").lower():
        out = ["Windows client"]
    return out + databases(row)


_HINT_RE = re.compile(r"(?<![a-z])(?:(ms)?sql|ora(cle)?)(?![a-z])", re.I)


def needs_word(row: dict, tier: str) -> bool:
    """A machine the notes of the estimate must name: its OS licence is not settled or it runs a database that needs one."""
    return decision(row, tier) in (UNDECIDED, OWN_HOST) or any(
        p in ("SQL Server", "Oracle Database", "Windows client") for p in products(row, tier))


def render(inv: dict, facts: Facts, tier_of, stamp: str) -> str:
    """migration/licences.md: the answers per product, the machines, the questions."""
    rows = [(r, tier_of(r.get("os", ""))) for r in inv["rows"]]
    held = [(r, t, products(r, t)) for r, t in rows]
    names = [n for n in list(PRODUCTS) + ["Windows client"] if any(n in p for _, _, p in held)]
    out = ["<!-- %s -->" % stamp, "# Licences", "", DISCLAIMER, ""]
    questions: list[str] = []

    def of(name: str) -> str:
        return ", ".join(r["row"] for r, _, p in held if name in p)

    for name in names:
        out += ["## %s (%s)" % (name, of(name)), ""]
        if name not in PRODUCTS:
            out += ["No fact covers a Windows client licence on a server.", ""]
            questions.append("Microsoft: may the Windows client licence run at a cloud provider? (%s)" % of(name))
            continue
        p = PRODUCTS[name]
        for label, answer in (("in the TCP price", p.in_price), ("own licence on a shared ECS", p.shared),
                              ("own licence on a dedicated host", p.dedicated), ("what the customer has to show", p.proof)):
            word, text = answer.read(facts)
            shown = text if answer is p.proof and word == YES else "%s, %s" % (word, text)
            out.append("- %s: %s" % (label, shown))
            if word == OPEN and answer.word != OPEN:
                questions.append("Knowledge base: %s, %s: the fact is gone or changed" % (name, label))
        out.append("")
        # nobody asks a vendor about an own licence the customer does not bring
        asks = ", ".join(r["row"] for r, t, held_ in held if name in held_
                         and (name in ("SQL Server", "Oracle Database") or decision(r, t) != IN_PRICE))
        questions += ["%s (%s)" % (q, asks) for q in p.questions if asks]

    out += ["## Machines", "", "| row | product | the customer says | OS licence in the estimate |", "|---|---|---|---|"]
    for r, t, p in held:
        if p:
            said = " ".join((r.get("licence") or "nothing").split()).replace("|", "/")
            out.append("| %s | %s | %s | %s |" % (r["row"], ", ".join(p), said, decision(r, t) or "none needed"))
    if not any(p for _, _, p in held):
        out.append("| none | | | |")
    open_ = [r["row"] for r, t, _ in held if decision(r, t) == UNDECIDED]
    if open_:
        questions.insert(0, "Customer: does he bring own licences or take them from TCP? (%s)" % ", ".join(open_))
    both = [r["row"] for r, t, _ in held if databases(r) and t in TIER_PRODUCT
            and statement(r.get("licence") or "") == OWN and not _OS_RE.search(r["licence"])]
    if both:
        questions.append("Customer: do his own licences cover the operating system or the database only? (%s)"
                         % ", ".join(both))
    own = [r["row"] for r, t, _ in held if decision(r, t) == OWN]
    if own or any(t not in ("windows", "open linux") for r, t, _ in held if decision(r, t) == UNDECIDED):
        questions.append("TCP: is a Linux ECS with an own licence billed at the open Linux row? The estimate takes it so "
                         "and no fact carries it%s" % (" (%s)" % ", ".join(own) if own else ""))
    named = facts.says("KB-6EWX", r"names Windows Server ([\d, and]+\d) as the sublicensed versions")
    outside = [r["row"] for r, _, p in held if named and "Windows Server" in p and decision(r, "windows") != OWN_HOST
               and not any(y in r["os"] for y in re.findall(r"\d{4}", named.group(1)))]
    if outside:
        questions.append("TCP: the Microsoft clause of the service description names Windows Server %s only [%s], what "
                         "holds for the other versions? (%s)" % (named.group(1), facts.cite("KB-6EWX"), ", ".join(outside)))
    hint = [r["row"] for r, _, p in held if _HINT_RE.search(r.get("name", ""))
            and not {"SQL Server", "Oracle Database"} & set(p)]
    if hint:
        questions.append("Customer: the machine name points to a database, does SQL Server or an Oracle database run "
                         "there? (%s)" % ", ".join(hint))
    if any(r.get("source") == "vmware" for r, _ in rows) and not any(r.get("software") for r, _ in rows):
        questions.append("Customer: on which machines do SQL Server and Oracle Database run? The export does not say")
    out += ["", "## Questions", ""] + (["- %s" % q for q in questions] or ["- none"])
    return "\n".join(out) + "\n"
