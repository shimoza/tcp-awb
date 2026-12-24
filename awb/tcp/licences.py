"""The licence check of `awb migrate licences`: Windows Server, SQL Server, Red Hat, SUSE and Oracle per machine.

For each product: is the licence part of the TCP price, may the customer bring his own on shared machines or only on a
dedicated host, what does he have to show. An answer stands on facts of the knowledge base alone. Each is written next
to the words its fact must still carry, read when the command runs: when the fact is missing, retired without a
successor, expired or says something else the answer is "open", the line names the fact and its question comes back.
A general rule of a vendor is a `Topic`: it is shown as his terms while the customer's own agreement decides. What only
Telekom, a vendor or the customer can say is asked of him, once per inventory with the machines behind it.

What the customer says about his licences comes from a column of the inventory ("own licences with Software Assurance"),
the software (SQL Server, Oracle Database) too: an RVTools export knows neither, unless he adds them as attributes.
The estimate asks `decision` which price row a machine takes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from awb.tcp.rvtools import Facts

DISCLAIMER = ("This is a technical reading of the service description and the documentation. It is no legal advice: "
              "the licence terms of the vendor and the customer's own contract decide.")
YES, NO, OPEN = "yes", "no", "open"


@dataclass(frozen=True)
class Answer:
    word: str
    text: str = ""
    needs: tuple[tuple[str, str], ...] = ()        # (fact id, the words it must carry)

    def problem(self, facts: Facts) -> str:
        """Why the facts do not carry the text, empty when they do."""
        return ", ".join(dict.fromkeys(p for p in (facts.problem(i, words) for i, words in self.needs) if p))

    def cited(self, facts: Facts) -> str:
        return "%s [%s]" % (self.text, facts.cite(*(i for i, _ in self.needs)))

    def read(self, facts: Facts) -> tuple[str, str]:
        """The answer with its ids, or open when a fact no longer carries it."""
        problem = self.problem(facts)
        if problem or not self.needs:
            return OPEN, "no fact carries it" + (" (%s)" % problem if problem else "")
        return self.word, self.cited(facts)


@dataclass(frozen=True)
class Rest:
    """What stays a question although a rule is known: whom to ask with what a fact says to it."""
    question: str
    known: Answer | None = None

    def text(self, facts: Facts) -> str:
        if self.known is None or self.known.problem(facts):
            return self.question
        return "%s %s" % (self.question, self.known.cited(facts))


@dataclass(frozen=True)
class Topic:
    """A question the facts answer in general. When they do not stand the question itself is asked, else its rest."""
    label: str
    answer: Answer
    question: str
    rest: tuple[Rest, ...] = ()
    vendor: str = ""                # whose terms say it, empty for the documents of the platform

    def line(self, facts: Facts) -> str:
        word, text = self.answer.read(facts)
        if word == OPEN:
            return "%s: %s, %s" % (self.label, word, text)
        if not self.vendor:
            return "%s: %s" % (self.label, text)
        ids = text[len(self.answer.text):]
        return "%s: %s's terms say that %s; your own agreement decides%s" % (self.label, self.vendor, self.answer.text, ids)


@dataclass(frozen=True)
class Product:
    name: str
    vendor: str
    in_price: Answer
    shared: Answer          # own licence on a shared ECS
    dedicated: Answer       # own licence on a dedicated host
    proof: Answer
    topics: tuple[Topic, ...] = ()
    questions: tuple[Rest, ...] = ()        # what no fact answers


def _tier(words: str) -> Answer:
    return Answer(YES, "the price of an ECS flavor has a row for it", (("KB-WFB7", words),))


_NOTHING = Answer(OPEN)
_SOCKETS = Answer(YES, "he confirms with the vendor first that the licence may be used on a dedicated host; for a licence "
                  "counted by sockets or physical cores the console shows both numbers of the host",
                  (("KB-VW7J", r"confirm with the licence provider first"), ("KB-VW7J", r"counted by physical sockets")))
_LINUX_OWN = r"%s.{0,80}as the OSs that support BYOL"
_MAKER = ("KB-SOBG", r"where the software manufacturer permits it")
_MS_HOST = "only a physical or dedicated host may run it"

_OUTSOURCER = Rest("Telekom: is the operator of TCP an Authorized Outsourcer of Microsoft, with no Listed Provider behind the "
                   "service?", Answer(YES, "No public source says so, a written statement is needed",
                                      (("KB-6F4P", r"No public source was found.*ask for a written statement"),)))
_AGREEMENT = Rest("Microsoft: does the customer's own agreement (edition, purchase date, Software Assurance) match these "
                  "general terms?")
_MS_SHARED = Topic("the vendor's rule for shared servers", Answer(
    YES, "a subscription licence or one with active Software Assurance may run on shared servers of an Authorized "
         "Outsourcer; the service description of TCP is narrower",
    (("KB-RI5H", r"subscription licences or licences with active Software Assurance.*Windows Server and SQL Server.*"
                 r"on shared servers of an Authorized Outsourcer"), ("KB-RI5H", r"is narrower"))),
    "Microsoft: under which terms may an own licence run on shared servers of a provider?", vendor="Microsoft")
_WHICH = ("Microsoft: which own licences may run on a dedicated host of a provider (edition, purchase date, Software "
          "Assurance) and which proof does the customer need?")
_MS_DEDICATED = Topic("the vendor's rule for a dedicated host", Answer(
    YES, "it may run on servers of an Authorized Outsourcer that serve this customer only; this clause asks for no Software "
         "Assurance",
    (("KB-QEZP", r"managed by an Authorized Outsourcer when all these devices are and stay fully dedicated"),
     ("KB-QEZP", r"asks for no Software Assurance"))), _WHICH, (_OUTSOURCER, _AGREEMENT), "Microsoft")
_VIRTUAL = (r"By virtual machine: its virtual cores, at least %s per machine.{0,90}open to subscription licences or active "
            r"Software Assurance only")


def _cores(kb_id: str, server: str, words: str, machine: str, number: str, question: str) -> Topic:
    return Topic("how the cores are counted", Answer(
        YES, "all physical cores of the host count, %s; the virtual cores of the machine count instead (at least %s) only "
             "with a subscription licence or active Software Assurance" % (server, machine),
        ((kb_id, r"all physical cores.{0,40}" + words), (kb_id, _VIRTUAL % number))), question, vendor="Microsoft")


_UPDATES = Topic("own licence, the updates", Answer(
    YES, "the platform gives no update repositories, the customer sets up his own",
    (("KB-IV4U", r"BYOL gets no internal update repositories"),
     ("KB-IV4U", r"provides and configures working update repositories himself"))),
    "Telekom: where does a Linux ECS with an own licence get its updates?")
_REDHAT = Topic("own subscription at a cloud provider", Answer(
    YES, "it may run at a provider Red Hat has authorized for Cloud Access",
    (("KB-FHJT", r"authorized by Red Hat for Cloud Access"),)), "", (
        Rest("Red Hat or Telekom: does TCP take part in Cloud Access, the programme for own subscriptions?",
             Answer(YES, "The catalogue of Red Hat does not say", (("KB-RC36", r"does not say whether TCP takes part"),))),),
    "Red Hat")
_REDHAT_PROOF = Answer(YES, "enough units bought, not counted by physical attributes alone",
                       (("KB-FHJT", r"enough units are bought, the units are not based on physical attributes alone"),))
_SUSE = Topic("own subscription at a cloud provider", Answer(
    YES, "it may run in a public cloud that SUSE has certified and lists on its page",
    (("KB-TLOJ", r"public clouds that SUSE has certified and lists"),)), "", (
        Rest("SUSE: is TCP an eligible public cloud for own subscriptions?",
             Answer(YES, "The page of SUSE does not name it", (("KB-NUMG", r"does not name T Cloud Public"),))),), "SUSE")
_SUSE_PROOF = Answer(YES, "the subscription registered in the SUSE Customer Center",
                     (("KB-TLOJ", r"first registers the subscription in the SUSE Customer Center"),))


def _linux(name: str, vendor: str, tier: str, guide: str | None, topic: Topic | None = None,
           proof: Answer = _NOTHING) -> Product:
    own = Answer(YES, "if the vendor's terms permit it", ((("KB-WSHM", _LINUX_OWN % guide), _MAKER))) if guide \
        else _NOTHING
    ask = "%s: do the terms of the subscription allow its use at a cloud provider and what does the customer have to show?" \
        % vendor
    topics = (replace(topic, question=ask), _UPDATES) if topic else (_UPDATES,)
    return Product(name, vendor, _tier(tier), own, own, proof, topics, () if topic else (Rest(ask),))


_EDITION = Rest("Customer: which edition of Oracle Database is it?",
                Answer(YES, "The Oracle-optimized servers of TCP take the Enterprise Edition only",
                       (("KB-U7RP", r"Enterprise Edition with the customer's own license \(BYOL\) only"),)))
_EDITION_RE = re.compile(r"\boracle\b[^,;/+]*\b(enterprise|standard|express|personal|EE|SE ?[12]?|XE)\b", re.I)
"""The software column names the edition of the Oracle database, not the one of another product beside it."""
_COUNT = r"No Oracle document gives a vCPU count for a shared ECS or for part of a Dedicated Host"

PRODUCTS = {p.name: p for p in (
    Product("Windows Server", "Microsoft", _tier(r"\bWindows\b"),
            Answer(NO, _MS_HOST, (("KB-SOBG", r"Windows Server and Microsoft SQL Server licences to Physical and "
                                              r"Dedicated Hosts"),)),
            Answer(YES, "on a physical or dedicated host",
                   (("KB-SOBG", r"Physical and Dedicated Hosts"),
                    ("KB-6VVI", r"Windows Server and SQL Server licenses .{0,40}may be used"))),
            _SOCKETS, (_MS_SHARED, _MS_DEDICATED,
                       _cores("KB-ABTB", "at least 8 per processor and 16 per server",
                              r"at least 8 per processor and 16 per server", "8", "8", _WHICH))),
    Product("SQL Server", "Microsoft",
            Answer(NO, "no ECS price row holds it, the licence is included in the managed RDS for SQL Server only",
                   (("KB-WFB7", r"carried a SQL Server line"), ("KB-752O", r"RDS for SQL Server with the licence included"))),
            Answer(NO, _MS_HOST, (("KB-SOBG", r"may not run on a shared ECS"),)),
            Answer(YES, "on a physical or dedicated host", (("KB-752O", r"own licence on a Dedicated Host"),
                                                           ("KB-6VVI", r"SQL Server licenses .{0,40}may be used"))),
            _SOCKETS, (_MS_SHARED, _MS_DEDICATED,
                       _cores("KB-QJB3", "at least 4 per processor", r"at least four per processor", "4", "four",
                              "Microsoft: does the edition with its Software Assurance cover a dedicated host of a provider, "
                              "and how are its cores counted?"),
                       Topic("managed RDS for SQL Server", Answer(
                           YES, "the licence is included and an own one is not supported; Standard adds nothing to the "
                                "instance rate, Enterprise is charged on top",
                           (("KB-72QA", r"License Included model only and does not support bring your own license"),
                            ("KB-72QA", r"Standard rows add nothing to the instance rate, the Enterprise rows are charged on "
                                        r"top"))),
                             "Telekom: what does the licence of SQL Server cost in RDS and may an own one be used there?"))),
    _linux("Red Hat Enterprise Linux", "Red Hat", r"RedHat Linux", "Red Hat Enterprise Linux", _REDHAT, _REDHAT_PROOF),
    _linux("SUSE Linux Enterprise", "SUSE", r"SUSE Linux", "SUSE Linux Enterprise Server", _SUSE, _SUSE_PROOF),
    _linux("SUSE for SAP", "SUSE", r"SUSE for SAP", None, _SUSE, _SUSE_PROOF),
    _linux("Oracle Linux", "Oracle", r"Oracle Linux", "Oracle Enterprise Linux"),
    Product("Oracle Database", "Oracle",
            Answer(NO, "the ECS price rows know operating systems only, on the Oracle-optimized servers and in the "
                       "managed services the customer brings the licence",
                   (("KB-WFB7", r"six operating system tiers"), ("KB-U7RP", r"own license \(BYOL\) only"),
                    ("KB-7C3L", r"always provides the licence for an Oracle DBMS"))),
            Answer(OPEN, "no Oracle document gives a count for it", (("KB-YGDP", _COUNT),)),
            Answer(OPEN, "no Oracle document gives a count for a part of the host", (("KB-YGDP", _COUNT),)), _NOTHING,
            (Topic("how the cores are counted", Answer(
                YES, "all cores where the database is installed or runs count, multiplied by the core factor (0.5 for current "
                     "Xeon and EPYC); the vCPU rule for named clouds does not name TCP",
                (("KB-OBB6", r"T Cloud Public \(TCP\) is not named"),
                 ("KB-2V3G", r"cores multiplied by the core factor.*Xeon and AMD EPYC processors have the factor 0\.5"))),
                   "Oracle: may the database run on a shared ECS or a dedicated host and how are the cores counted there?",
                   (Rest("Oracle: how many cores count for a database on a shared ECS and on a part of a dedicated host? The "
                         "answer is needed in writing"),), "Oracle"),
             Topic("Oracle-optimized servers of TCP", Answer(
                 YES, "one Enterprise Edition licence for every 4 vCPUs",
                 (("KB-SCPY", r"One Oracle Database Enterprise Edition licence is needed for every 4 vCPUs"),)),
                   "Telekom: how many Oracle licences do the Oracle-optimized servers need?")),
            (_EDITION,)),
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


def host_only(facts: Facts) -> bool:
    """Whether the facts still say that an own Windows licence may not run on a shared machine."""
    return PRODUCTS["Windows Server"].shared.read(facts)[0] == NO


def decision(row: dict, tier: str, facts: Facts | None = None) -> str:
    """How the estimate takes the OS licence of a machine whose OS falls under `tier` of the price records. With
    `facts` the dedicated host of an own Windows licence is told only while its fact stands, else it is open."""
    if tier not in TIER_PRODUCT:
        return NO_LICENCE
    text = row.get("licence") or ""
    said = statement(text)
    if said == OWN and databases(row) and not _OS_RE.search(text):
        said = UNDECIDED                # his licence may be the one of the database: he is asked
    if said == OWN and tier == "windows":
        return OWN_HOST if facts is None or host_only(facts) else UNDECIDED
    return said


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


_BILLED = Rest("Telekom: at which price row is a Linux ECS with an own licence billed? The estimate takes the open Linux row.",
               Answer(YES, "The user guide says that the customer does not pay for the OS licence, no document names the row",
                      (("KB-TIGS", r"does not pay for the OS licence.*says which price row"),)))


def render(inv: dict, facts: Facts, tier_of, stamp: str) -> str:
    """migration/licences.md: the answers per product, the machines, the questions."""
    rows = [(r, tier_of(r.get("os", ""))) for r in inv["rows"]]
    held = [(r, t, products(r, t)) for r, t in rows]
    names = [n for n in list(PRODUCTS) + ["Windows client"] if any(n in p for _, _, p in held)]
    out = ["<!-- %s -->" % stamp, "# Licences", "", DISCLAIMER, ""]
    asked: dict[str, list[str]] = {}         # question -> the machines behind it, each question once

    def ask(question: str, ids: list[str]) -> None:
        held_ids = asked.setdefault(question, [])
        held_ids += [i for i in ids if i not in held_ids]

    named_edition = {r["row"] for r, _ in rows if _EDITION_RE.search(r.get("software") or "")}

    def of(name: str) -> list[str]:
        return [r["row"] for r, _, p in held if name in p]

    for name in names:
        out += ["## %s (%s)" % (name, ", ".join(of(name))), ""]
        if name not in PRODUCTS:
            out += ["No fact covers a Windows client licence on a server.", ""]
            ask("Microsoft: may the Windows client licence run at a cloud provider?", of(name))
            continue
        p = PRODUCTS[name]
        # a fact a topic stands on brings back the question of the topic when it is gone
        covered = {i for t in p.topics for i, _ in t.answer.needs}
        for label, answer in (("in the TCP price", p.in_price), ("own licence on a shared ECS", p.shared),
                              ("own licence on a dedicated host", p.dedicated), ("what the customer has to show", p.proof)):
            word, text = answer.read(facts)
            shown = text if answer is p.proof and word == YES else "%s, %s" % (word, text)
            out.append("- %s: %s" % (label, shown))
            if word == OPEN and answer.word != OPEN and not covered >= {i for i, _ in answer.needs}:
                ask("Knowledge base: %s, %s: the fact is gone or changed (%s)" % (name, label, answer.problem(facts)), [])
        out += ["- " + t.line(facts) for t in p.topics] + [""]
        # nobody asks a vendor about an own licence the customer does not bring
        rows_ = [r["row"] for r, t, held_ in held if name in held_
                 and (name in ("SQL Server", "Oracle Database") or decision(r, t) != IN_PRICE)]
        for t in p.topics if rows_ else ():
            for q in [t.question] if t.answer.problem(facts) else [x.text(facts) for x in t.rest]:
                ask(q, rows_)
        for x in p.questions if rows_ else ():
            open_rows = [i for i in rows_ if not (x is _EDITION and i in named_edition)]
            if open_rows:
                ask(x.text(facts), open_rows)

    out += ["## Machines", "", "| row | product | the customer says | OS licence in the estimate |", "|---|---|---|---|"]
    for r, t, p in held:
        if p:
            said = " ".join((r.get("licence") or "nothing").split()).replace("|", "/")
            out.append("| %s | %s | %s | %s |" % (r["row"], ", ".join(p), said, decision(r, t, facts) or "none needed"))
    if not any(p for _, _, p in held):
        out.append("| none | | | |")
    open_ = [r["row"] for r, t, _ in held if decision(r, t) == UNDECIDED]
    if open_:
        asked = {"Customer: does he bring own licences or take them from TCP?": open_, **asked}
    both = [r["row"] for r, t, _ in held if databases(r) and t in TIER_PRODUCT
            and statement(r.get("licence") or "") == OWN and not _OS_RE.search(r["licence"])]
    if both:
        ask("Customer: do his own licences cover the operating system or the database only?", both)
    own = [r["row"] for r, t, _ in held if decision(r, t) == OWN]
    if own or any(t not in ("windows", "open linux") for r, t, _ in held if decision(r, t) == UNDECIDED):
        ask(_BILLED.text(facts), own)
    clause = r"names Windows Server ([\d, and]+\d) as the sublicensed versions"
    problem = facts.problem("KB-6EWX", clause)
    named = None if problem else facts.says("KB-6EWX", clause)
    outside = [r["row"] for r, _, p in held if "Windows Server" in p and decision(r, "windows") != OWN_HOST
               and not (named and any(y in r["os"] for y in re.findall(r"\d{4}", named.group(1))))]
    if outside and named:
        ask("Telekom: the Microsoft clause of the service description names Windows Server %s only [%s], what holds for the "
            "other versions?" % (named.group(1), facts.cite("KB-6EWX")), outside)
    elif outside:
        ask("Telekom: which Windows Server versions do the Microsoft terms of the service description cover? No fact carries "
            "it (%s)" % problem, outside)
    hint = [r["row"] for r, _, p in held if _HINT_RE.search(r.get("name", ""))
            and not {"SQL Server", "Oracle Database"} & set(p)]
    if hint:
        ask("Customer: the machine name points to a database, does SQL Server or an Oracle database run there?", hint)
    if any(r.get("source") == "vmware" for r, _ in rows) and not any(r.get("software") for r, _ in rows):
        ask("Customer: on which machines do SQL Server and Oracle Database run? The export does not say", [])
    out += ["", "## Questions", ""] + (["- %s%s" % (q, " (%s)" % ", ".join(ids) if ids else "") for q, ids in asked.items()]
                                      or ["- none"])
    return "\n".join(out) + "\n"
