"""The word lists of wipe mode: legal forms, company, title, role, label and section words, the lists of rules/
(first names, source platforms, standards, the German and Russian known words) and the checks that read them
(`_known_word`, `_person_known`, `_generic_word` ...). One family of the wipe rules (F1 step 8); the package text is
awb/intake/wipe/__init__.py.
"""
from __future__ import annotations

import functools
import re

from awb import codes, patterns
from awb import dewords as _dewords
from awb import words as _word_lists
from awb.intake.wipe import _list
from awb.intake.wipe.basic import _FUNCTION_WORDS, _OPENERS, _STOP_SINGLES, _TOOL_WORDS
from awb.matcher import Span, fold_text


# --------------------------------------------------------------------------- word lists of wipe mode

_LEGAL_WORDS = frozenset(w.casefold() for w in (
    "GmbH", "gGmbH", "mbH", "AG", "KG", "KGaA", "SE", "Ltd", "Limited", "Inc", "LLC", "LLP", "Corp", "Co", "eV",
    "eG", "OHG", "GbR", "UG", "plc", "SAS", "SARL", "BV", "NV", "ApS", "Oy", "Kanzlei", "PartG", "mbB", "Sp",
    "ООО", "ОАО", "ЗАО", "ПАО", "АО", "ИП", "НКО", "ГУП", "ФГУП", "ТОО",
))
_GENERIC_COMPANY_WORDS = frozenset(w.casefold() for w in (
    "Beratung", "Consulting", "Consultants", "Services", "Service", "Systems", "Systeme", "Solutions", "Software",
    "Logistik", "Logistics", "Technik", "Technologies", "Technology", "Group", "Gruppe", "Holding", "Partner",
    "Partners", "International", "Deutschland", "Germany", "Europe", "Europa", "Global", "Bank", "Versicherung",
    "Industrie", "Industries", "Industrial", "Engineering", "Networks", "Network", "Digital", "Data", "Cloud",
    "Media", "Medien", "Energie", "Energy", "Handel", "Trading", "Transport", "Spedition", "Immobilien", "Verlag",
    "Werke", "Werk", "Labs", "Lab", "Studio", "Agentur", "Agency", "Institut", "Institute", "Stiftung",
    "Foundation", "Verein", "Verband", "Association", "Company", "Unternehmen", "Firma", "Kanzlei", "Praxis",
    "Klinik", "Clinic", "Hospital", "Krankenhaus", "Universität", "University", "Hochschule", "Schule", "School",
    "Stadt", "Stadtwerke", "Gemeinde", "Landkreis", "Kreis", "Bundesamt", "Ministerium", "Ministry", "Amt",
    "Behörde", "Office", "Center", "Centre", "Zentrum", "Management", "Capital", "Invest", "Investment",
    "Automotive", "Pharma", "Chemie", "Chemicals", "Textil", "Food", "Retail", "Express", "Mobile", "Mobil",
    "Online", "Design", "Marketing", "Sales", "Vertrieb", "Entwicklung", "Development", "Research", "Forschung",
    "Innovation", "Innovations", "Communications", "Kommunikation", "Telecom", "Telekom", "Informatik", "Infra",
    "Infrastructure", "Infrastruktur", "Security", "Sicherheit", "Consult", "Projekt", "Project", "Projects",
    "Team", "Teams", "Support", "Operations", "Betrieb", "Portal", "Shop", "Store", "Market", "Markt", "Haus",
    "House", "Home", "Nord", "Süd", "West", "Ost", "North", "South", "East", "Mitte", "Central", "Neue", "Neuer",
    "Deutsche", "Deutscher", "Deutsches", "Erste", "Erster", "Allgemeine", "Allgemeiner", "Vereinigte",
    "Internationale", "Europäische", "European", "German", "Swiss", "Schweizer", "Austrian", "Österreichische",
))
_ROLE_WORDS = frozenset(w.casefold() for w in (
    "Senior", "Junior", "Lead", "Head", "Chief", "Manager", "Director", "Consultant", "Architect", "Engineer",
    "Developer", "Administrator", "Admin", "Analyst", "Specialist", "Expert", "Officer", "President", "Vice",
    "Executive", "Partner", "Associate", "Assistant", "Coordinator", "Owner", "Sales", "Account", "Key",
    "Projektleiter", "Projektleiterin", "Geschäftsführer", "Geschäftsführerin", "Leiter", "Leiterin", "Berater",
    "Beraterin", "Architekt", "Architektin", "Entwickler", "Entwicklerin", "Mitarbeiter", "Mitarbeiterin",
    "Vorstand", "Prokurist", "Abteilung", "Bereich", "Team", "CEO", "CTO", "CIO", "CFO", "COO", "CISO", "CSO",
    "Solutions", "Solution", "Cloud", "Security", "Product", "Produkt", "Service", "Services", "Customer",
    "Kunde", "Kunden", "Technical", "Technischer", "Technische", "Principal", "Staff", "Member", "Mitglied",
    "Presales", "Pre-Sales", "Delivery", "Operations", "Infrastructure", "Platform", "Plattform", "Data",
    "Business", "Development", "Enterprise", "Global", "Regional", "Digital", "Program", "Programme", "Project",
    "Projekt", "Portfolio", "Strategy", "Strategie", "Transformation", "Migration", "Governance", "Compliance",
    "Risk", "Quality", "Qualität", "Testing", "Test", "Support", "Trainer", "Dozent", "Referent", "Coach",
    "Mentor", "Intern", "Student", "Werkstudent", "Praktikant", "Freelancer", "Contractor", "Extern", "External",
    "Internal", "Intern", "Guest", "Gast", "Moderator", "Moderatorin", "Host", "Speaker", "Sprecher",
    "Interviewer", "Teilnehmer", "Teilnehmerin", "Participant", "Attendee", "Author", "Autor", "Editor",
    "Desk", "Hotline", "Helpdesk", "Servicedesk", "Service-Desk", "Center", "Centre", "Zentrale", "Leitstelle",
    "Operations", "Betrieb", "Team", "Office", "Backoffice", "Frontoffice",
    "руководитель", "руководителя", "директор", "директора", "начальник", "начальника", "заместитель", "заместителя",
    "менеджер", "менеджера", "инженер", "инженера", "архитектор", "архитектора", "администратор", "администратора",
    "специалист", "специалиста", "консультант", "консультанта", "аналитик", "аналитика", "разработчик", "разработчика",
    "ведущий", "старший", "младший", "главный", "генеральный", "технический", "коммерческий", "финансовый",
    "бухгалтер", "бухгалтера", "отдел", "отдела", "департамент", "департамента", "служба", "службы", "управление",
    "управления", "проекта", "проектов", "продаж", "разработки", "эксплуатации", "поддержки", "безопасности",
    "информационной", "информационных", "технологий", "инфраструктуры", "сопровождения", "внедрения",
))
_GENERIC_ADDRESSEES = frozenset(w.casefold() for w in (
    "zusammen", "alle", "all", "everyone", "everybody", "team", "folks", "guys", "both", "beide", "Damen", "Herren",
    "Sir", "Madam", "Sirs", "friends", "Freunde", "Leute", "miteinander", "colleagues", "Kollegen", "Kolleginnen",
    "Kollegin", "Kollege", "Mitarbeiter", "Mitarbeiterinnen", "Kunde", "Kunden", "Kundin", "Partner", "Nutzer",
    "User", "Users", "Mitglied", "Mitglieder", "Teilnehmer", "Teilnehmende", "Gäste", "Guests", "there", "world",
    "Welt", "again", "nochmal", "Herr", "Herrn", "Frau", "Mr", "Mrs", "Ms", "Dr", "Prof", "Dear", "liebe", "lieber",
    "коллеги", "друзья", "все", "всем", "команда", "господа", "уважаемые",
))
_TITLE_WORDS = frozenset(w.casefold() for w in (
    "Herr", "Herrn", "Frau", "Hr", "Hrn", "Fr", "Mr", "Mrs", "Ms", "Mx", "Dr", "Prof", "Dipl", "Ing", "Mag", "Sir", "Lord",
    "Lady", "Dame", "г-н", "г-жа", "господин", "госпожа", "тов", "товарищ", "уважаемый", "уважаемая", "Madame",
    "Monsieur", "Mme", "M", "Signor", "Signora", "Don", "Doña",
))
_PARTICLE_WORDS = frozenset(("von", "van", "de", "zu", "vom", "zur", "der", "den", "dem", "la", "le", "du", "del",
                             "della", "di", "da", "dos", "das", "el", "al", "bin", "ibn", "ben", "af", "av", "ter"))
_MONTHS_DAYS = frozenset(w.casefold() for w in (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
    "Dezember", "January", "February", "March", "May", "June", "July", "October", "December", "Montag", "Dienstag",
    "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag", "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov",
    "Dec", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Mo", "Di", "Mi", "Do", "Fr", "Sa", "So",
    "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
    "декабря", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье",
))
_NEUTRAL_LABELS = frozenset(w.casefold() for w in (
    "note", "notes", "hinweis", "hinweise", "betreff", "subject", "date", "datum", "time", "zeit", "uhrzeit",
    "summary", "zusammenfassung", "action", "actions", "action item", "action items", "todo", "to do", "todos",
    "decision", "decisions", "entscheidung", "entscheidungen", "question", "questions", "frage", "fragen",
    "answer", "antwort", "q", "a", "f", "moderator", "interviewer", "agenda", "topic", "topics", "thema", "themen",
    "result", "results", "ergebnis", "ergebnisse", "status", "next", "next steps", "nächste schritte", "source",
    "quelle", "warning", "warn", "error", "errors", "fehler", "info", "debug", "trace", "fatal", "critical",
    "example", "examples", "beispiel", "output", "input", "step", "steps", "schritt", "option", "options",
    "pro", "contra", "cons", "pros", "risk", "risks", "risiko", "risiken", "due", "deadline", "location", "ort",
    "attendees", "anwesend", "abwesend", "absent", "present", "re", "aw", "fw", "fwd", "wg", "cc", "to", "from",
    "von", "an", "kunde", "customer", "firma", "company", "note to self", "important", "wichtig", "tip", "tipp",
    "hint", "caution", "attention", "achtung", "usage", "syntax", "returns", "return", "raises", "args",
    "arguments", "parameters", "parameter", "description", "beschreibung", "title", "titel", "name", "id",
    "type", "typ", "value", "wert", "default", "see", "siehe", "references", "reference", "link", "links", "url",
    "path", "pfad", "file", "datei", "version", "stand", "author", "autor", "owner", "reviewer", "approver",
    "total", "summe", "gesamt", "sum", "note", "remark", "remarks", "bemerkung", "bemerkungen", "comment",
    "comments", "kommentar", "kommentare", "thanks", "danke", "ps", "pps", "nb", "key", "keys", "host", "hosts",
    "server", "client", "user", "password", "passwort", "login", "region", "zone", "project", "projekt", "image",
    "flavor", "flavour", "size", "price", "preis", "cost", "kosten", "unit", "quantity", "menge", "amount",
    "label", "labels", "tag", "tags", "scope", "goal", "ziel", "ziele", "context", "kontext", "background",
    "hintergrund", "problem", "solution", "lösung", "approach", "ansatz", "assumption", "assumptions", "annahme",
    "annahmen", "constraint", "constraints", "requirement", "requirements", "anforderung", "anforderungen",
    "спикер", "говорящий", "unbekannter sprecher", "unknown speaker", "unbekannt", "unknown", "conference room",
    "meeting room", "голос", "собеседник", "собеседница", "person", "stimme", "voice", "caller", "anrufer", "anruferin",
    "room", "raum", "sprecherin", "teilnehmerin", "guest", "gast", "besprechungsraum", "konferenzraum", "переговорная", "участник",
    "speaker", "sprecher", "participant", "participants", "teilnehmer", "me", "ich", "you", "du", "sie", "system",
    "assistant", "bot", "ai", "chatgpt", "claude", "gpt", "model", "human", "user", "operator", "support", "sales",
    "presenter", "transcript", "recording", "chat", "message", "nachricht", "sender", "recipient", "empfänger",
    "absender", "phone", "telefon", "tel", "fax", "mail", "e-mail", "email", "mobile", "mobil", "web", "www",
    "http", "https", "ftp", "ssh", "smtp", "imap", "dns", "ip", "vpn", "api", "cli", "ui", "gui", "sdk", "os",
    "todo", "fixme", "xxx", "bug", "feature", "task", "aufgabe", "aufgaben", "milestone", "meilenstein", "phase",
    "sprint", "release", "build", "deploy", "deployment", "test", "tests", "prod", "dev", "stage", "staging",
    "примечание", "тема", "дата", "время", "вопрос", "ответ", "итог", "итоги", "решение", "решения", "статус",
    "задача", "задачи", "участники", "автор", "источник", "пример", "внимание", "важно", "спасибо", "ошибка",
    "file id", "part id", "kind", "state", "notes", "totals", "states", "outputs", "files", "customer", "date",
    "interviewee", "interviewed", "befragter", "befragte", "interviewpartner", "interviewpartnerin", "respondent",
    "fazit", "vorschlag", "vorschläge", "vereinbarung", "vereinbarungen", "beschluss", "beschlüsse", "aufgabe",
    "aufgaben", "nächster schritt", "offen", "erledigt", "klärung", "anmerkung", "anmerkungen", "bemerkung",
    "zusammenfassung", "protokoll", "begrüßung", "einleitung", "abschluss", "diskussion", "präsentation", "demo",
    "pause", "ende", "start", "top", "tagesordnungspunkt", "punkt", "notiz", "memo", "update", "feedback",
    "rückmeldung", "bedarf", "lösung", "termin", "budget", "angebot", "vertrag", "conclusion", "proposal",
    "agreement", "resolution", "clarification", "remark", "presentation", "break", "item", "need", "date",
    "offer", "contract", "hinweis", "wichtig", "achtung", "frage", "antwort", "vorname", "nachname", "e-mail",
    "telefon", "mobil", "rolle", "role", "funktion", "function", "firma", "abteilung", "department", "standort",
    "antwort", "ergebnis", "ergebnisse", "nächste schritte", "next steps", "open items", "offene punkte", "todo",
    "action items", "entscheidungen", "decisions", "teilnehmer", "attendees", "anwesend", "entschuldigt",
    "abwesend", "verteiler", "distribution", "anlagen", "attachments", "anhang", "attachment", "betreff", "subject",
    "von", "an", "cc", "bcc", "datum", "uhrzeit", "ort", "location", "dauer", "duration", "agenda", "ziel", "goal",
    "ziele", "goals", "status", "fortschritt", "progress", "risiken", "risks", "abhängigkeiten", "dependencies",
    "annahmen", "assumptions", "kosten", "costs", "nutzen", "benefit", "benefits", "aufwand", "effort", "zeitplan",
    "timeline", "meilensteine", "milestones", "verantwortlich", "responsible", "owner", "zuständig",
    "описание", "результат", "ожидаемый результат", "фактический результат", "шаги", "шаг", "предусловия",
    "предусловие", "постусловия", "статус", "комментарий", "комментарии", "действие", "действия", "проверка",
    "проверки", "условие", "условия", "данные", "вход", "выход", "ожидание", "причина", "следствие", "замечание",
    "замечания", "риск", "риски", "срок", "сроки", "приоритет", "категория", "тип", "версия", "окружение", "среда",
    "сценарий", "сценарии", "кейс", "тест", "тесты", "этап", "этапы", "цель", "цели", "задача", "задачи", "вывод",
    "выводы", "итого", "всего", "сумма", "количество", "стоимость", "цена", "название", "наименование", "номер",
    "адрес", "телефон", "почта", "email", "сайт", "контакты", "реквизиты", "подпись", "печать", "м.п.", "место",
))

_GERMAN_LOCAL = _dewords.load()
"""The local German word list of this host (awb/dewords.py, D-W1): the hunspell de_DE words after its leak guard,
never committed (GPL). Empty when the file is missing: the wipe then works on the hand list alone. A registered form
of the vault is replaced whatever list carries the word (the register runs before every guessing rule)."""
_GERMAN_KNOWN = _list("known-words-de.txt") | (_GERMAN_LOCAL - _list("known-words-de.txt", section="compound-parts"))
"""German words of tender, minutes and architecture texts (rules/known-words-de.txt) and the local list."""

_COMPOUND_HEADS = (
    "verzeichnis", "blatt", "nachweis", "frist", "stelle", "bereich", "wesen", "referat", "amt", "ordnung", "satzung",
    "gesetz", "schein", "buch", "karte", "nummer", "kennung", "antrag", "bescheid", "erklärung", "preis",
    "erfassung", "verwaltung", "abrechnung", "steuerung", "regelung", "versorgung", "entsorgung", "beschaffung",
    "haltung", "wartung", "pflege", "betreuung", "beratung", "schulung", "bildung", "forschung", "lehre",
    "zentrum", "zentrale", "dienst", "werk", "werke", "betrieb", "betriebe", "leitung", "leiter", "leiterin",
    "architektur", "vergleich", "konzept", "modell", "plan", "planung", "bericht", "analyse", "übersicht",
    "strategie", "migration", "betrieb", "management", "verwaltung", "sicherheit", "lösung", "struktur", "prozess",
    "system", "systeme", "plattform", "umgebung", "landschaft", "anbindung", "verbindung", "schnittstelle",
    "schätzung", "rechnung", "kalkulation", "kosten", "preise", "liste", "tabelle", "matrix", "katalog",
    "handbuch", "dokument", "beschreibung", "anforderung", "anforderungen", "bedingungen", "vereinbarung",
    "vertrag", "angebot", "ausschreibung", "phase", "phasen", "schritt", "schritte", "plattformen", "dienste",
    "dienst", "service", "services", "netz", "netze", "netzwerk", "speicher", "server", "datenbank", "datenbanken",
    "cluster", "zone", "zonen", "region", "regionen", "standort", "standorte", "zugang", "zugriff", "verfahren",
    "richtlinie", "richtlinien", "vorgabe", "vorgaben", "kriterien", "kennzahlen", "ziele", "ziel", "bild",
    "situation", "zustand", "stand", "status", "ablauf", "abläufe", "workflow", "workflows", "test", "tests",
    "abnahme", "übergabe", "einführung", "umstellung", "umzug", "ablösung", "erneuerung", "modernisierung",
    "konsolidierung", "virtualisierung", "automatisierung", "standardisierung", "optimierung", "skalierung",
    "sicherung", "wiederherstellung", "notfall", "wartung", "support", "schulung", "dokumentation", "team",
    "teams", "leitung", "leiter", "leiterin", "verantwortung", "rolle", "rollen", "gremium", "gremien",
    "projekt", "projekte", "szenario", "fächer", "sätze", "zeiten", "fenster", "regel", "regeln", "eintrag", "einträge",
)
"""German compound nouns end in a known head: Zielarchitektur, Kostenvergleich, Betriebsmodell, Sollkonzept."""


def _compound_known(low: str) -> bool:
    return len(low) >= 7 and any(low.endswith(h) and len(low) >= len(h) + 3 for h in _COMPOUND_HEADS)

_COMPOUND_PARTS = _list("known-words-de.txt", section="compound-parts")
"""Words that are a part of a German compound noun but not safe as a word of their own, because a person may carry
one as a surname (Zoll, Platz, Schutz) or because it is no word alone (leit, schalt): the section compound-parts of
rules/known-words-de.txt, which the word lists of the run rule and of the learned forms do not read."""
_NAME_TAILS = frozenset((
    "berg", "berge", "berger", "bach", "bacher", "mann", "stein", "steiner", "feld", "felde", "felden", "felder",
    "baum", "garten", "gärtner", "hof", "hoff", "hofer", "hofen", "haus", "hausen", "hauser", "dorf", "dorff", "burg",
    "burger", "thal", "thaler", "tal", "wald", "walde", "walder", "meier", "meyer", "maier", "mayer", "müller",
    "schmidt", "schmid", "schmitt", "schmied", "bauer", "becker", "weber", "fischer", "schneider", "koch", "richter",
    "wolf", "wolff", "vogel", "winter", "sommer", "stern", "brück", "brücken", "brink", "kamp", "horst", "rath",
    "roth", "beck", "busch", "born", "bruch", "hagen", "heim", "heimer", "holz", "kirch", "kirchen", "kirchner",
    "land", "lein", "ling", "reich", "rich", "ring", "schild", "stadt", "stedt", "stätt", "strom", "ström", "wirth",
    "zahn", "hardt", "hart", "bert", "brecht", "fried", "mund", "ward", "wein", "eisen", "gold", "rosen", "linden",
    "eich", "eck", "ecke", "meister", "macher", "knecht", "korn", "kopf", "bein", "fleisch", "bier", "herr", "blut",
    "wurst", "schein", "abend", "kind", "sang", "stock", "steiger", "kreuz", "kreutz", "acker", "auer", "egger", "eder",
    "huber", "inger", "ingen", "hafen", "haven", "furt", "fels", "scheid", "münster", "brunn", "brunnen", "zell",
    "moos", "hain", "laub", "kranz", "zweig", "halter", "winkel", "brand", "brandt", "schulte", "weg", "kastel",
    "loh", "born", "sund", "ried", "rieder", "feller", "sperger", "städter", "länder", "dörfer", "häuser", "bühl",
    "büttel", "rode", "roda", "leben", "witz", "itz", "ow", "see", "bronn", "hude", "wörth", "werth", "werder",
    "markt", "hall", "kofen", "weiler", "willer", "kogel", "spitz", "jäger", "schuster", "schreiber", "könig",
    "kaiser", "graf", "ritter", "vogt", "voigt", "schulz", "schulze", "krüger", "wagner", "zimmer", "kraft", "kern",
    "sturm", "frank", "lang", "lange", "klein", "kurz", "jung", "braun", "schwarz", "weiß", "weiss", "groß", "gross",
))
"""The last part of German surnames and place names (Rosenberg, Kaufmann, Neustadt, Buchholz, Kirchhof): a word
whose last part is one is never read as a compound noun, whatever its first part."""
_COMPOUND_LINKS = ("s", "es", "n", "en", "e", "er")
_COMPOUND_PLURALS = ("en", "n", "e", "s", "er")
_NOUN_COMPOUND_MIN = 8


_NAME_HEADS = frozenset(("nord", "norden", "süd", "süden", "ost", "osten", "west", "westen", "wester", "oster",
                         "sankt", "bad", "alt", "neu", "ober", "unter", "nieder", "hohen", "groß", "klein"))
"""Words that open place names and surnames (Westerwelle, Nordhorn, Oberursel): never the first part of a compound."""


def _noun_part(low: str) -> bool:
    """One part of a German compound: a word of four letters or more of rules/known-words-de.txt or of its
    section compound-parts. Never a first name of the list."""
    return len(low) >= 4 and low not in _FIRST_NAMES and (low in _GERMAN_KNOWN or low in _COMPOUND_PARTS)


def _noun_split(low: str, depth: int) -> bool:
    for i in range(4, len(low) - 3):
        head, tail = low[:i], low[i:]
        if depth == 0 and (head in _NAME_HEADS or any(head.endswith(k) and head[:-len(k)] in _NAME_HEADS
                                                      for k in _COMPOUND_LINKS)):
            continue
        if not (_noun_part(head) or any(head.endswith(k) and _noun_part(head[:-len(k)]) for k in _COMPOUND_LINKS)):
            continue
        if tail in _NAME_TAILS or any(tail.endswith(k) and tail[:-len(k)] in _NAME_TAILS for k in _COMPOUND_PLURALS):
            continue
        if _noun_part(tail) or any(tail.endswith(k) and _noun_part(tail[:-len(k)]) for k in _COMPOUND_PLURALS):
            return True
        if depth < 1 and _noun_split(tail, depth + 1):
            return True
    return False


@functools.lru_cache(maxsize=4096)
def _noun_compound(word: str) -> bool:
    """A German compound noun of two or three known parts (Kundenportal, Schutzbedarf, Tarifverwaltung): a capital
    first, eight letters or more, every part a word of the German list (with the sounds a compound puts between its
    parts and a plural ending on the last one) and its last part no part of a surname or a place name (`_NAME_TAILS`).
    The check invalidates a candidate the way `invalidate_result` of a pattern recognizer does in Microsoft Presidio
    (MIT licence, presidio-analyzer/presidio_analyzer/pattern_recognizer.py): the shape proves the match is no
    name. Written here for German compounds, with the splitter of `patterns._two_words` as its model."""
    low = word.casefold()
    if (len(low) < _NOUN_COMPOUND_MIN or not word[:1].isupper() or word.isupper() or not low.isalpha()
            or low in _FIRST_NAMES):
        return False
    return _noun_split(low, 0)


_VALUE_WORD_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")


def _noun_value(value: str) -> bool:
    """A candidate that is German nouns and no name: at least one word is a compound of known parts
    (`_noun_compound`), every other word is known, none is a first name of the list, each starts with a capital.
    Lagerleitstand, Schichtführung; Technische Bestandsführung; Lieferantenportal. A first name or a word no list
    knows keeps the candidate and a noun ending alone proves nothing: a surname may end in -ung."""
    words = _VALUE_WORD_RE.findall(value)
    if not words or any(w.casefold() in _FIRST_NAMES or not w[:1].isupper() or w.isupper() for w in words):
        return False
    nouns = [w for w in words if _noun_compound(w)]
    return bool(nouns) and all(w in nouns or _known_word(w) for w in words)


_SOURCE_PLATFORM_WORDS = _list("source-platforms.txt")
"""The vendors, products and services of the source platforms and of a typical estate (rules/source-platforms.txt)."""
_STANDARD_WORDS = _list("standards.txt")
_FIRST_NAMES = _list("first-names.txt")
"""Common first names of the languages of this host's material; a first name is a name even when the public corpus
carries the word (Peter, Michael, Jan, Max, Will, Mark) (rules/first-names.txt)."""
_RUSSIAN_KNOWN = _list("known-words-ru.txt")

_GERMAN_NOUN_SUFFIXES = ("ung", "ungen", "heit", "heiten", "keit", "keiten", "schaft", "schaften", "tion",
                         "tionen", "ität", "itäten", "ierung", "ierungen")
_GERMAN_SUFFIX_MIN = 8
_GERMAN_FUNCTION = _list("sentence-openers.txt", section="german-function")
"""German prepositions, conjunctions and adverbs that open a sentence with a capital: never a name, trimmed off a run."""
_EXTRA_KNOWN = _list("allowed-terms.txt", section="intake-seed", single=True)
"""Words the public corpus lacks that typical architecture, contract and agile texts carry (rules/allowed-terms.txt)."""
_COMMON_WORDS = frozenset(_word_lists.load_plain(_word_lists.COMMON_FILE)) - _FIRST_NAMES
"""Plain English words, lowercase (rules/common-words.txt, the Moby lists): a capitalised word on it is no candidate
on its own. A first name is never on it for the purpose (Rose, Mark, Bill)."""
_NAME_WORDS = _list("name-words.txt") - _FIRST_NAMES
"""Plain English words the Moby lists also hold as a name or a place, so rules/common-words.txt leaves them out (amend,
born, care, dare; rules/name-words.txt, ask 2026-12-08-tcp-7zmx-1): in lower case a word, never a name alone; a
learned form of one matches only capitalised where it stands as a name; capitalised alone at the start of a line, a
cell or a sentence no candidate of the run rule. A first name is never on it for the purpose."""
_TECH_CANON = frozenset(t for t in _word_lists.load_plain(_word_lists.TECH_FILE, fold=False)
                        if t.casefold() not in _FIRST_NAMES)
_TECH_TERMS = frozenset(t.casefold() for t in _TECH_CANON)
_PRODUCT_FIRST_NAMES = (frozenset(w for t in _word_lists.load_plain(_word_lists.TECH_FILE) for w in t.split())
                        | _SOURCE_PLATFORM_WORDS | _STANDARD_WORDS) & _FIRST_NAMES
"""The first names of rules/first-names.txt that a product or standards list names too (Julia, Pascal, Alma, Crystal):
the loaders drop them, so that a first name always stays a candidate; `_section_number_before` lets one stand where
a requirements list puts a term (B-143, ask 2026-12-16-tcp-bqxi-10)."""
_SECTION_BEFORE_RE = re.compile(r"(?:^|\|)[ \t]*\d{1,3}(?:\.\d{1,3})+\.?[ \t]*(?:\|[ \t]*)?$")


def _section_number_before(text: str, a: int) -> bool:
    """The word at `a` stands right after a section number of two levels or more (5.3, 5.3.1) on its line or in the
    table cell before its own (| 5.3 | X |): the place of a term in a requirements list."""
    line = text[text.rfind("\n", 0, a) + 1:a]
    return bool(_SECTION_BEFORE_RE.search(line))
"""Vendor and technical terms the documentation lacks (rules/tech-terms.txt): Sapphire Rapids, KVM, Credential Guard."""
_TECH_SINGLE = frozenset(t for t in _TECH_TERMS if " " not in t)
_TECH_MULTI = frozenset(t for t in _TECH_TERMS if " " in t)
_TECH_FORMS = _TECH_SINGLE | _TECH_MULTI | frozenset(t.replace(" ", "-") for t in _TECH_MULTI)
"""Every spelling the vocabulary knows: a term of several words also with hyphens (Sapphire-Rapids)."""
_TECH_MARKED = sorted((t for t in _TECH_CANON if not t.isalpha() or t != t.lower()), key=len, reverse=True)
"""The terms that are marked in a text: those written with a capital, a digit or a sign (KVM, Hyper-V, Credential
Guard). A plain lower-case tool name (grep, curl) is known but never marked: it gives no candidate by itself."""


class WordAlternation:
    """A pattern `before lead WRAP(t1|t2|...) tail` of many words, matched exactly as `re` matches it, only faster.

    `re` tries every alternative at every position where the lookbehind `before` holds: a list of six hundred terms
    cost 3 to 9 microseconds per character of text (dev ask of 2026-12-10). Here a small search finds the next place
    where `before` holds and the first character of a term follows `lead`; there only the terms that start with that
    character are tried, in the order of the list. The first match at the leftmost place wins, as in `re`. A
    character that only IGNORECASE joins to the first one of a term (the long s) tries the whole list. No term is
    empty. `finditer` and `search` give `re.Match` objects of the text with the groups of `wrap` and `tail`."""

    def __init__(self, terms, before: str, lead: str, wrap: str, tail: str, flags: int = 0, piece=re.escape):
        terms = list(terms)
        groups: dict[str, list[str]] = {}
        for t in terms:
            groups.setdefault(t[0].lower(), []).append(piece(t))
        self._full = re.compile(lead + wrap % ("|".join(piece(t) for t in terms) or "(?!)") + tail, flags)
        self._sub = {k: re.compile(lead + wrap % "|".join(v) + tail, flags) for k, v in groups.items()}
        firsts = "".join(sorted(groups))
        self._starts = re.compile(before + lead + "(?P<first>[%s])" % re.escape(firsts), flags) if firsts else None

    def search(self, text: str, pos: int = 0):
        if self._starts is None:
            return None
        while (m := self._starts.search(text, pos)) is not None:
            found = self._sub.get(m.group("first").lower(), self._full).match(text, m.start())
            if found is not None:
                return found
            pos = m.start() + 1
        return None

    def finditer(self, text: str):
        pos = 0
        while (m := self.search(text, pos)) is not None:
            yield m
            pos = m.end()


_TECH_RE = WordAlternation(_TECH_MARKED, r"(?<![\w-])", "", "(?:%s)", r"(?![\w-])", re.I,
                           piece=lambda t: re.escape(t).replace(r"\ ", "[ \\t-]"))

_CODE_BACKTICK_RE = re.compile(r"`[^`\n]{1,400}`")
_CODE_FENCE_RE = re.compile(r"^[ \t]*(```|~~~)[^\n]*\n.*?^[ \t]*\1[^\n]*$", re.S | re.M)
"""A fenced block from its opening line to its closing line. A fence that is never closed (a paste that was cut off, a
chat export) opens no block: the rest of the document stays prose and gives its candidates (P2 of the review of
2026-12-22: every name after such a line stayed, silent)."""
_CODE_LINE_RE = re.compile(
    r"^[ \t]*(?:"
    r"[$#][ \t]+(?:sudo[ \t]+)?[a-z][\w.+-]*(?:[ \t]+(?:-{1,2}[A-Za-z]|[/~.$|'\"])|[ \t]*$)"   # $ cmd, # cmd -x
    r"|(?:sudo[ \t]+)?[a-z][\w.+-]*[ \t]+-{1,2}[A-Za-z][\w=-]*(?:[ \t]|$)[^\n]*['\"|/]"   # cmd -Ec 'pattern' /path
    r"|[a-z][\w.+-]*[ \t]+[^\n]*[ \t]-{1,2}[A-Za-z][\w=-]*[^\n]*[ \t]\|[ \t]"            # cmd ... -x ... | cmd
    r")",
    re.M)


def _code_spans(text: str) -> list[Span]:
    """The spans of a text that read as code and not as prose: a backtick span, a fenced block with both its fence
    lines, a line that is a
    shell command (a leading $ or # before a command word, a command with flags like -Ec and a quoted pattern, a path
    or a pipe). They give no candidates (the register still replaces a registered form in them)."""
    if not text:
        return []
    return [Span(a, b, "code") for a, b in _code_ranges(text)]


@patterns.text_cache()
def _code_ranges(text: str) -> tuple[tuple[int, int], ...]:
    out = [(m.start(), m.end()) for m in _CODE_FENCE_RE.finditer(text)]
    out += [(m.start(), m.end()) for m in _CODE_BACKTICK_RE.finditer(text)]
    for m in _CODE_LINE_RE.finditer(text):
        end = text.find("\n", m.end())
        out.append((m.start(), len(text) if end < 0 else end))
    return tuple(out)


def _tech_spans(text: str) -> list[Span]:
    """The spans of the vendor and technical terms of rules/tech-terms.txt in a text (Sapphire Rapids, KVM)."""
    return [Span(a, b, "tech") for a, b in _tech_ranges(text)] if text else []


@patterns.text_cache()
def _tech_ranges(text: str) -> tuple[tuple[int, int], ...]:
    # the same text comes back many times in one intake and the answer depends on the text alone
    return tuple((m.start(), m.end()) for m in _TECH_RE.finditer(text))


_PLATFORM_NAMES = ("Open Telekom Cloud", "T Cloud Public", "Telekom Cloud", "Telekom Cloud Public",
                   "Open Sovereign Cloud")
"""The names of the platform itself; with the services of rules/services.tsv the compound product names of the
platform (`_platform_ranges`)."""
_PLATFORM_WORD_RE = re.compile(r"[^\W\d_]+")
_PLATFORM_GAP_RE = re.compile(r"[ \t]*-[ \t]*|[ \t]+")


@functools.lru_cache(maxsize=1)
def _platform_parts() -> dict[str, tuple[tuple[str, ...], ...]]:
    """Every compound product name of the platform as its parts in lower case, indexed by each of its parts: the
    platform names and the services of rules/services.tsv of two words or more (Elastic Cloud Server)."""
    names = set(_PLATFORM_NAMES) | {n for n in _table_column("services.tsv", (1, 4)) if len(n.split()) >= 2}
    index: dict[str, set[tuple[str, ...]]] = {}
    for name in names:
        parts = tuple(p.casefold() for p in _PLATFORM_WORD_RE.findall(name))
        if len(parts) >= 2:
            for p in set(parts):
                index.setdefault(p, set()).add(parts)
    return {k: tuple(sorted(v)) for k, v in index.items()}


def _near_part(word: str, part: str) -> bool:
    """A word a speech to text or a typo made of a part of a product name (Telecom for Telekom, Publik for Public):
    the same first letter, five letters or more, one letter apart (two from eight letters on)."""
    if len(part) < 5 or not word or word[0] != part[0] or abs(len(word) - len(part)) > 2:
        return False
    limit = 2 if len(part) >= 8 else 1
    prev = list(range(len(part) + 1))
    for i, c in enumerate(word, 1):
        cur = [i]
        for j, d in enumerate(part, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (c != d)))
        prev = cur
    return prev[-1] <= limit


@patterns.text_cache()
def _platform_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """The stretches of a text that are a compound product name of the platform (`_platform_parts`), every part as
    written or one of them as a speech to text heard it (Open Telecom Cloud, T Cloud Publik, Elastic Cloud Serwer;
    B-143): a part of one is never a name."""
    index = _platform_parts()
    words = [(m.start(), m.end(), m.group(0).casefold()) for m in _PLATFORM_WORD_RE.finditer(text)]
    out: set[tuple[int, int]] = set()
    for i, (_, _, low) in enumerate(words):
        for parts in index.get(low, ()):
            for k, part in enumerate(parts):
                if part != low or i - k < 0 or i - k + len(parts) > len(words):
                    continue
                run = words[i - k:i - k + len(parts)]
                if not all(_PLATFORM_GAP_RE.fullmatch(text[x[1]:y[0]]) for x, y in zip(run, run[1:])):
                    continue
                fuzzy = [w for w, p in zip(run, parts) if w[2] != p]
                if len(fuzzy) <= 1 and all(_near_part(w[2], p) for w, p in zip(run, parts) if w[2] != p):
                    out.add((run[0][0], run[-1][1]))
    return tuple(sorted(out))


def _platform_part(text: str, a: int, b: int) -> bool:
    """The words of text[a:b] all stand inside a compound product name of the platform."""
    ranges = _platform_ranges(text)
    return bool(ranges) and all(any(x <= a + m.start() and a + m.end() <= y for x, y in ranges)
                                for m in _PLATFORM_WORD_RE.finditer(text[a:b]))


def _common_word(word: str) -> bool:
    """A plain English word (or a technical term) that is not a first name: no candidate on its own."""
    low = word.casefold().strip(".,;:!?()[]\"'")
    return bool(low) and low not in _FIRST_NAMES and (low in _COMMON_WORDS or low in _TECH_SINGLE)


def _plain_value(value: str) -> bool:
    """A candidate of one word (or hyphenated words) that is all plain English or technical: Outcome, SCORECARD,
    KVM, Sapphire-Rapids. A run of several capitalised words is never plain here: the run rule stands."""
    value = value.strip()
    if not value or re.search(r"\s", value):
        return False
    if value.casefold().strip(".,;:!?()[]\"'") in _TECH_FORMS:
        return True
    parts = [p for p in re.split(r"-+", value.strip(".,;:!?()[]\"'")) if p]
    return bool(parts) and all(p.isalpha() and _common_word(p) for p in parts)


_TECH_PLURAL_RE = re.compile(r"[a-z]?[A-Z]{2,6}(?:s|es)")
_TECH_ACRONYM_RE = re.compile(r"[A-Z][A-Z0-9]{1,3}")
_TECH_COMPOUND_RE = re.compile(r"[A-Za-z][a-z0-9]*(?:-[a-z0-9]+)+")


def _technical_word(word: str) -> bool:
    """A word that is a technical term by its shape or by the list, never a person or a place (DMZ 1): an acronym of
    up to four capitals (ECS, VPC) and the plural of one (VMs, IPs, ECSs, VPCs, SGs, vCPUs); a hyphen compound in
    lower case, its first letter a capital at most (pre-shared, pre-shared-key, web-01), none of whose parts is a first
    name (anna-lena); a word of the section intake-seed of rules/allowed-terms.txt."""
    word = word.strip(".,;:!?()[]\"'")
    if not word:
        return False
    if _TECH_PLURAL_RE.fullmatch(word) or _TECH_ACRONYM_RE.fullmatch(word) or word.casefold() in _EXTRA_KNOWN:
        return True
    if _abbreviation_plural(word) or _product_inflection(word):
        return True
    return bool(_TECH_COMPOUND_RE.fullmatch(word)) and not any(p in _FIRST_NAMES for p in word.casefold().split("-"))


def _table_column(name: str, columns: tuple[int, ...]) -> set[str]:
    """The cells of `columns` (0 based) of rules/<name>, a tab separated list with # comments; each cell split at |."""
    out: set[str] = set()
    try:
        lines = (patterns.RULES_DIR / name).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        for i in columns:
            if i < len(cells):
                out.update(c.strip() for c in cells[i].split("|") if c.strip())
    return out


@functools.lru_cache(maxsize=1)
def _product_words() -> frozenset[str]:
    """The single words of the product and service names the rules files know, case folded: the TCP services of the
    service description and their other names (rules/services.tsv), the TCP services and aliases of the facts
    dataset (rules/dataset-aliases.tsv, rules/facts-mapping.tsv), the tags (rules/tags.txt), the vendor and
    technical terms of one word (rules/tech-terms.txt) but a plain capitalised one (a code name may be a surname;
    Cooper of Cooper Lake). Every word of a name of several words counts on its own (Gateway of NAT
    Gateway, Host of Dedicated host); a first name of the list and a word of under two letters never."""
    names = (_table_column("services.tsv", (1, 4)) | _table_column("dataset-aliases.tsv", (0, 2))
             | _table_column("facts-mapping.tsv", (2, 3)) | set(_list("tags.txt"))
             | {t for t in _TECH_CANON if " " not in t and not re.fullmatch(r"[A-Z][a-z]+", t)})
    out: set[str] = set()
    for name in names:
        for w in re.split(r"[\s/()|,]+", name):
            w = w.strip(".,;:!?\"'").casefold()
            if (len(w) >= 2 and any(c.isalpha() for c in w) and w not in _FIRST_NAMES and w not in _FUNCTION_WORDS
                    and w not in _LEGAL_WORDS):
                out.add(w)
    return frozenset(out)


def _product_term(word: str) -> bool:
    """A product word in any of its forms: a word of the product lists as written or inflected (`_product_inflection`),
    the plural of an acronym (EIPs, VMs) or of a known abbreviation (GaussDBs). Never learned as a form of a name and
    never wiped as a piece of a name value. A bare acronym is not one here: a surname in capitals (ZRBL) is learned."""
    word = word.strip(".,;:!?()[]\"")
    return bool(word) and (bool(_TECH_PLURAL_RE.fullmatch(word.rstrip("'’"))) or _abbreviation_plural(word)
                           or _product_inflection(word))


_QUANTITY_FIRSTS = frozenset(("max", "min"))
"""First names of the list that are also the short form of maximum and minimum (Max size, Min. Anzahl)."""
_MEASURE_NOUNS = frozenset((
    "size", "sizes", "bandwidth", "number", "count", "value", "length", "throughput", "speed", "limit", "rate",
    "quota", "capacity", "connections", "instances", "sessions", "memory", "storage", "disk", "nodes", "retention",
    "duration", "timeout", "latency", "load", "price", "cost", "costs", "volume", "files", "requests", "rules",
    "größe", "bandbreite", "anzahl", "wert", "durchsatz", "länge", "kapazität", "grenze", "menge", "leistung",
    "laufzeit", "dauer", "speicher", "preis", "kosten", "verbindungen", "regeln",
))
"""Nouns of a quantity that Max or Min abbreviates before them (Max size 1000 Mbit/s, Min. Anzahl 2)."""


def _quantity_abbreviation(text: str, a: int, b: int) -> bool:
    """Max or Min at text[a:b] is the short form of maximum or minimum: a product word, a technical word, a noun of
    a quantity or a number follows it (Max EIPs: 20, Max size 1000 Mbit/s, Min 2 nodes). Max with a verb or a
    surname after it stays a name (Max hat, Max Zrbl)."""
    if text[a:b].casefold() not in _QUANTITY_FIRSTS:
        return False
    m = re.match(r"\.?[ \t]+([^\s:;,()]+)", text[b:b + 60])
    if not m:
        return False
    nxt = m.group(1)
    return (nxt[:1].isdigit() or nxt.casefold().strip(".") in _MEASURE_NOUNS or _product_term(nxt)
            or _technical_word(nxt))


def _trim_product_words(text: str, a: int, b: int):
    """The span of a name value of several words without the product words at its ends (Anna EIPs -> Anna): None
    when nothing is left or only Max or Min before a product word (Max EIPs), else the (start, end) of what is left,
    the same span when no end is a product word."""
    words = [(a + m.start(), a + m.end()) for m in re.finditer(r"\S+", text[a:b])]

    def product(x: int, y: int) -> bool:
        return _product_term(text[x:y].strip(".,;:!?()[]\"'"))

    i, j = 0, len(words)
    while i < j and product(*words[j - 1]):
        j -= 1
    while i < j and product(*words[i]):
        i += 1
    if (i, j) == (0, len(words)):
        return a, b
    if i >= j:
        return None
    x, y = words[i][0], words[j - 1][1]
    while y > x and text[y - 1] in ".,;:!?()[]\"'":
        y -= 1
    if j - i == 1 and _quantity_abbreviation(text, x, y):
        return None
    return x, y


_PRODUCT_ENDINGS = ("'s", "’s", "s'", "s’", "'", "’", "es", "s", "ern", "en", "er", "n", "e")
"""The English plural and possessive and the German case and plural endings a product word takes in prose
(EIPs, EIP's, the EIPs' IDs, ECSs, Gateways, der Gateways, den Hosts)."""


def _product_inflection(word: str) -> bool:
    """A product or service word of the lists (`_product_words`) with an English or German ending: EIPs, EIP's,
    EIPs', DeHs, Gateways, ECSs. The word as written is the business of the lists it comes from (the corpus, the
    vocabulary, the tech terms), so a missing list still gives fewer exemptions, never more. Never a name (dev ask
    2026-12-09-tcp-x7k2-1: the plural of the product word for public IPs became a person). A first name of the list
    and a word whose base is one stay out (Annas)."""
    raw = word.strip(".,;:!?()[]\"")
    low = raw.casefold()
    if not low or low in _FIRST_NAMES or not any(c.isalpha() for c in low):
        return False
    for ending in _PRODUCT_ENDINGS:
        if not low.endswith(ending):
            continue
        base = low[:-len(ending)]
        if len(base) < (2 if ending[:1] in "s'’" else 4):
            continue   # a German ending only after a word of four letters or more (Hosts, Gateways; Ase is no AS)
        if base not in _FIRST_NAMES and base in _product_words():
            return True
    return low.endswith("ies") and low[:-3] + "y" in _product_words()   # Proxies, Registries


_ABBREV_SHAPE_RE = re.compile(r"[A-Z][A-Za-z0-9]{1,8}")


def _abbreviation_plural(word: str) -> bool:
    """The plural of an abbreviation or product the lists know (GaussDBs, TaurusDBs): s or es after a word of two to
    nine letters with a capital after its first letter that rules/stop-words.txt, rules/tech-terms.txt or the section
    intake-seed of rules/allowed-terms.txt holds (ask 2026-12-08-tcp-7zmx-1). A name in the plural (Annas, Müllers)
    has no second capital and stays a candidate."""
    for ending in ("es", "s"):
        stem = word[:-len(ending)]
        if not word.endswith(ending) or not _ABBREV_SHAPE_RE.fullmatch(stem) or not any(c.isupper() for c in stem[1:]):
            continue
        low = stem.casefold()
        if low not in _FIRST_NAMES and (low in _STOP_SINGLES or low in _TECH_FORMS or low in _EXTRA_KNOWN):
            return True
    return False


def _technical_value(value: str) -> bool:
    """A candidate whose every word is a technical word (`_technical_word`): no name of any class."""
    words = value.split()
    return bool(words) and all(_technical_word(w) for w in words)


_ORG_WORDS = frozenset(("team", "teams", "abteilung", "gruppe", "leitung", "büro", "board", "gremium", "ausschuss",
                        "referat", "bereich", "support", "service", "desk", "office", "committee", "council",
                        "department", "unit", "division", "management", "vorstand", "geschäftsführung", "betriebsrat",
                        "projektteam", "projektleitung", "architekturteam", "netzwerkteam", "einkauf", "vertrieb",
                        "buchhaltung", "it", "edv", "rz", "hotline", "helpdesk", "servicedesk"))
_ORG_TAILS = ("team", "abteilung", "gruppe", "leitung", "büro", "board", "gremium", "ausschuss", "referat", "bereich",
              "support", "service", "desk", "office", "kreis", "runde", "stelle")
_SECTION_WORDS = frozenset(("teil", "kapitel", "abschnitt", "anhang", "anlage", "annex", "appendix", "section", "part",
                            "schedule", "exhibit", "punkt", "phase", "variante", "option", "szenario", "teilprojekt",
                            "los", "stufe", "welle", "block", "modul", "gruppe", "klasse", "typ", "plan", "paket",
                            "arbeitspaket", "meilenstein", "schritt", "stage", "step", "wave", "tier", "level",
                            "chapter", "attachment", "figure", "table", "tabelle", "abbildung", "bild", "format",
                            "version", "release", "zone", "region", "cluster", "site", "standort", "halle", "gebäude",
                            "raum", "rack", "reihe", "spalte", "zeile", "position", "pos", "nr", "no", "item"))
_GENERIC_LOCALS = frozenset(("support", "info", "sales", "docs", "doc", "help", "noreply", "no-reply", "service", "kontakt",
                             "contact", "office", "team", "helpdesk", "admin", "hostmaster", "postmaster", "webmaster",
                             "abuse", "security", "billing", "invoice", "rechnung", "bewerbung", "jobs", "karriere",
                             "career", "press", "presse", "marketing", "newsletter", "news", "mail", "mailer",
                             "notifications", "notification", "alerts", "alert", "bounce", "do-not-reply", "donotreply",
                             "vertrieb", "einkauf", "buchhaltung", "zentrale", "empfang", "reception", "hr", "it", "edv",
                             "rz", "noc", "soc", "cert", "ops", "devops", "orders", "order", "shop", "store", "feedback",
                             "privacy", "datenschutz", "legal", "recht", "compliance", "partner", "partners", "vendors"))
_GERMAN_ADJ = frozenset("""klein groß gross lang kurz jung alt weiß weiss schwarz braun roth rot grün gruen neu frisch kühn
fromm stark schnell ernst wild voll reich arm fein hart weich hell dunkel früh spät breit schmal hoch tief schön klug lieb
treu mutig sauer süß bitter scharf mild still laut leise froh lustig fest lose nah fern nett rein fertig gut böse klar
eng weit dick dünn leicht schwer warm kalt heiß nass trocken grob glatt rau bunt grau blau gelb rosa lila""".split())
"""German adjectives that are also surnames (Klein, Lang, Groß, Weiß): known words, so that a surname learned from
a title is matched capitalised only and the adjective in the same text stays."""
_PRODUCT_LABEL_RE = re.compile(
    r"(?im)^[ \t>*_-]*(?:tools?|werkzeuge?|produkte?|products?|software|komponenten?|components?|hersteller|vendor|"
    r"manufacturer|lösung(?:en)?|solutions?|technologien?|technolog(?:y|ies)|plattform(?:en)?|platforms?|stack|"
    r"module?|lizenz(?:en)?|licen[cs]es?|versionen?|versions?|dienste|systeme?|anwendung(?:en)?|applications?|"
    r"backup-?tool|monitoring|ticketsystem|betriebssysteme?|datenbank(?:en)?|middleware|hypervisor|firewall|"
    r"loadbalancer|virtualisierung)[ \t]*:[ \t]*(?P<v>[^\n]{1,160}?)[ \t]*$")
"""A key-value line whose label announces a product or a vendor: its value is never a name candidate."""
_PARTICIPLE_RE = re.compile(r"(?:ge|be|ver|er|ent|zer|ein|aus|auf|ab|an|vor|zu|um|über|unter|durch|nach|mit|weg|her|hin|fort|zusammen)"
                            r"[a-zäöüß]{2,}(?:ierte|ierten|iertes|ierter|ene|enen|enes|ener|ete|eten|etes|eter|te|ten|tes|ter)")
"""Eingesetzte, Betroffene, Verwendete, Migrierte: a German participle with a verb prefix and an adjective ending."""
_LETTER_LINE_RE = re.compile(r"^[ \t>*_-]*[A-ZÄÖÜА-ЯЁ]\.[ \t]+\S")


def _org_word(w: str) -> bool:
    low = w.casefold().strip(".,;:!?()[]\"'")
    return low in _ORG_WORDS or (len(low) >= 7 and low.endswith(_ORG_TAILS))


def _speech_shaped(v: str) -> bool:
    """The value after a speaker label speaks: a question or an exclamation, a sentence that ends in a full stop,
    a lower-case ordinary word in it (so passt es, Ok, danke), or six words and more. Ticketsystem der IT,
    Version 6.3, srv-bkp-01 and 20 TB are data."""
    v = v.strip()
    if not v:
        return False
    if "?" in v or "!" in v:
        return True
    ws = [w.strip(".,;:()\"'") for w in v.split()]
    ws = [w for w in ws if w]
    if len(ws) >= 2 and v.endswith((".", "…")):
        return True
    for w in ws:
        low = w.casefold()
        if (w[:1].islower() and w.isalpha() and len(w) >= 2 and low not in _FUNCTION_WORDS
                and low not in _PARTICLE_WORDS and low not in _UNIT_WORDS and low not in _SYSTEM_USERS
                and low not in _GERMAN_FUNCTION):
            return True
    return len(ws) >= 6


def _lettered_list(text: str, line_start: int) -> bool:
    """The line at line_start stands in a list of lettered lines (A. B. C.): a neighbouring non-blank line starts
    with another single letter and a dot."""
    before = [l for l in text[:line_start].split("\n")[-3:-1] if l.strip()]
    nl = text.find("\n", line_start)
    after = [l for l in text[nl + 1:nl + 200].split("\n")[:2] if l.strip()] if nl >= 0 else []
    own = text[line_start:nl if nl >= 0 else len(text)]
    neighbours = ([before[-1]] if before else []) + ([after[0]] if after else [])
    return any(_LETTER_LINE_RE.match(l) and l.strip()[:1] != own.strip()[:1] for l in neighbours)


def _generic_local(value: str) -> bool:
    """The local part of a mail address names a role, not a person: support@, info@, noreply@."""
    local = value.split("@")[0].casefold().strip("<>\"' ")
    parts = [p for p in re.split(r"[._+-]", local) if p]
    if local in _GENERIC_LOCALS or local in _SYSTEM_USERS:
        return True
    return bool(parts) and all(p in _GENERIC_LOCALS or p in _SYSTEM_USERS or p.isdigit()
                               or (p.isalpha() and len(p) >= 3 and p not in _FIRST_NAMES and _known_word(p)) for p in parts)


def _letters(word: str) -> int:
    return sum(1 for c in word if c.isalpha())


def _generic_word(word: str, months: bool = True) -> bool:
    """A word that is never a name in a strong shape: a function word, a stop word, a title, a generic addressee,
    a role word, a neutral label, a legal form, a number, and (unless months is False) a month or a weekday."""
    low = word.casefold().strip(".,;:!?()[]\"'")
    if not low or not any(c.isalpha() for c in low):
        return True
    if low in _FIRST_NAMES:
        return False
    return (low in _FUNCTION_WORDS or low in _STOP_SINGLES or low in _TOOL_WORDS
            or low in _TITLE_WORDS or low in _GENERIC_ADDRESSEES or low in _ROLE_WORDS or low in _NEUTRAL_LABELS
            or (months and low in _MONTHS_DAYS) or low in _LEGAL_WORDS or low in _PARTICLE_WORDS
            or low in _UNIT_WORDS or low in _GERMAN_FUNCTION or _role_shape(low)
            or _contraction(low, lambda w: _generic_word(w, months)))


_SQL_WORDS = frozenset(w.casefold() for w in (
    "TRUNCATE", "EXEC", "EXECUTE", "CALL", "GRANT", "REVOKE", "ANALYZE", "ANALYSE", "MERGE", "UPSERT", "VACUUM",
    "EXPLAIN", "COMMIT", "ROLLBACK", "BEGIN", "DECLARE", "SET", "SHOW", "USE", "WITH", "UNION", "EXCEPT", "INTERSECT",
    "HAVING", "LIMIT", "OFFSET", "FETCH", "OVER", "PARTITION", "WINDOW", "CASE", "WHEN", "THEN", "ELSE", "END", "CAST",
    "COALESCE", "NULLIF", "EXISTS", "BETWEEN", "LIKE", "ILIKE", "DISTINCT", "ASC", "DESC", "NULLS", "FIRST", "LAST",
    "RETURNING", "CONFLICT", "NOTHING", "CASCADE", "RESTRICT", "CONSTRAINT", "REFERENCES", "CHECK", "UNIQUE", "INDEX",
    "VIEW", "SEQUENCE", "TRIGGER", "FUNCTION", "PROCEDURE", "SCHEMA", "DATABASE", "ROLE", "OWNER", "TABLESPACE",
    "VARCHAR", "INTEGER", "BIGINT", "SMALLINT", "SERIAL", "BOOLEAN", "TIMESTAMP", "NUMERIC", "DECIMAL", "TEXT", "JSONB",
    "JSON", "UUID", "BYTEA", "CHAR", "DATE", "TIME", "INTERVAL", "ARRAY", "ENUM", "PRIMARY", "FOREIGN", "KEY", "NOT",
    "NULL", "DEFAULT", "AUTO_INCREMENT", "IDENTITY", "GENERATED", "ALWAYS", "STORED", "VIRTUAL", "COLLATE", "ENGINE",
    "CHARSET", "COMMENT", "LOCK", "UNLOCK", "TABLES", "FLUSH", "PRIVILEGES", "IDENTIFIED", "PASSWORD", "BACKUP",
    "RESTORE", "DUMP", "LOAD", "COPY", "IMPORT", "EXPORT", "OUTER", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "NATURAL",
    "ORDER", "GROUP", "BY", "AS", "ON", "IN", "IS", "AND", "OR", "ALL", "ANY", "SOME", "TOP", "PERCENT", "ROWS",
    "ROW", "ONLY", "TIES", "RECURSIVE", "MATERIALIZED", "REFRESH", "CONCURRENTLY", "REINDEX", "CLUSTER", "LISTEN",
    "NOTIFY", "PREPARE", "DEALLOCATE", "SAVEPOINT", "RELEASE", "ISOLATION", "LEVEL", "READ", "WRITE", "SERIALIZABLE",
))
_CODE_KIND_WORDS = frozenset(w.casefold() for w in codes.KINDS) | frozenset(("fileid", "file", "code", "codes", "kind",
                                                                              "tcp", "hcs", "awb", "cust", "part"))
_UNIT_WORDS = frozenset(w.casefold() for w in (
    "TiB", "GiB", "MiB", "KiB", "PiB", "TB", "GB", "MB", "KB", "PB", "EB", "vCPU", "vCPUs", "GHz", "MHz", "Gbit", "Mbit",
    "Gbps", "Mbps", "Gbit/s", "Mbit/s", "IOPS", "SAS", "SATA", "SSD", "HDD", "NVMe", "RAM", "CPU", "GPU", "RPM", "ms",
    "Submillisecond", "Submillis", "EUR", "USD", "CHF", "Euro", "Cent", "Std", "Stk", "pcs", "Mio", "Mrd",
))


_CONTRACTION_RE = re.compile(r"(?i)(?P<stem>[^\W\d_]+?)(?:n['’]t|['’](?:s|re|ve|ll|d|m|t))")
_CONTRACTION_STEMS = frozenset("""i it he she we you they that there here what who where how let this these those
is are was were do does did have has had could would should must need ca wo sha ai""".split())
"""The short words of English contractions that no list holds (it's, I'm, can't, won't)."""


def _contraction(word: str, known) -> bool:
    """An English contraction (That's, they're, isn't) of a word that `known` knows or of a short pronoun; a first
    name with an apostrophe (Max's) is not one: it stays a name."""
    m = _CONTRACTION_RE.fullmatch(word.strip(".,;:!?()[]\"'"))
    if not m:
        return False
    stem = m.group("stem").casefold()
    return stem not in _FIRST_NAMES and (stem in _CONTRACTION_STEMS or known(stem))


_RU_WORD_RE = re.compile(r"[а-яё]{3,}(?:-[а-яё]{2,})*")
_RU_SURNAME_SHAPE_RE = re.compile(r"(?:[а-яё]{3,}(?:ов|ев|ёв|ова|ева|ёва|ский|ская|цкий|цкая|енко|швили|дзе)"
                                  r"|[а-яё]{4,}(?:ин|ина|ян|чук|юк|ич))$")


@functools.lru_cache(maxsize=65536)
def _russian_dictionary_word(low: str) -> bool:
    """A word of the Russian dictionary of this host in any case form (awb/dewords.py), which is no first name and
    has not the shape of a surname. A document writes headings, table cells and the parties of a contract with a
    capital (Стороны договорились, Файловый сервер, СЛУЖЕБНАЯ ЗАПИСКА): the blind pack of 2026-12-23 lost them to
    the rules that read a capitalised word as a name. Without the dictionary no word is one."""
    if not _RU_WORD_RE.fullmatch(low) or low in _FIRST_NAMES or _RU_SURNAME_SHAPE_RE.search(low):
        return False
    russian = _russian_dictionary()
    return bool(russian) and all(p in russian for p in low.split("-"))


def _russian_dictionary():
    """The Russian dictionary as the rules of the talks hold it (talk._russian_words): read once, at the moment
    the first reader asks, so that `awb clean measure` reads it before its laptop home is a throw-away one."""
    from awb.intake.wipe import talk

    return talk._russian_words()


def _known_word(word: str, suffix: bool = True) -> bool:
    """A word the run rule may not take for a name in proposed mode: a function word, a stop word, an opener, a
    tool name, a legal form, a month, a unit, a word of the public corpus or of the German list, a word with a long
    German noun suffix (not when `suffix` is False: a surname may end in -ung), a number or a code. Ligatures and
    look-alike letters are folded first."""
    from awb.matcher import fold_text
    raw = word.casefold().strip(".,;:!?()[]\"'")
    low = fold_text(word).casefold().strip(".,;:!?()[]\"'")
    if not low:
        return True
    for w in {raw, low}:
        if (w in _FUNCTION_WORDS or w in _STOP_SINGLES or w in _TOOL_WORDS
                or w in _OPENERS or w in _LEGAL_WORDS or w in _MONTHS_DAYS or w in _VOCAB
                or w in _ROLE_WORDS or w in _SOURCE_PLATFORM_WORDS or w in _UNIT_WORDS or w in _STANDARD_WORDS
                or w in _RUSSIAN_KNOWN or (w in _SQL_WORDS and word.isupper()) or (w in _CODE_KIND_WORDS and word.isupper())):
            return True
    if not any(c.isalpha() for c in low):
        return True
    if _russian_dictionary_word(raw):
        return True   # Согласовал, Стороны, Файловый: a Russian word that opens a cell, a heading or a sentence
    if _contraction(raw, lambda w: _known_word(w, suffix=suffix)):
        return True   # That's, they're: a known word with an apostrophe ending (B-117)
    if low in _runstate._RUN_EXEMPT:
        return True   # a value under a product label (Hersteller: Kemp) is a term of this run
    if _role_shape(raw):
        return True
    if "-" in low and len(low) >= 5 and all(_letters(p) < 3 or _known_word(p, suffix=suffix) for p in low.split("-")):
        return True   # Non-Disclosure: known parts
    # Netze, Europas, Mandanten: a plural or a genitive of a known word. The case form is looked up as written too:
    # folded, Endgeräten is endgeraten, whose stem no list holds (B-143)
    for w in {raw, low}:
        for ending in ("ern", "en", "er", "es", "e", "n", "s"):
            if w.endswith(ending) and len(w) - len(ending) >= 4 and w[:-len(ending)] in _VOCAB:
                return True
    if suffix and low not in _FIRST_NAMES and len(low) >= 7 and _PARTICIPLE_RE.fullmatch(low):
        return True   # Eingesetzte Werkzeuge: a participle opens the heading
    if suffix and len(low) >= _GERMAN_SUFFIX_MIN and low.endswith(_GERMAN_NOUN_SUFFIXES):
        return True
    if suffix and _compound_known(raw):
        return True
    return False


def _person_known(word: str) -> bool:
    """A word that cannot be a person's name: known, and not a first name of the list."""
    low = word.casefold().strip(".,;:!?()[]\"'")
    if low in _FIRST_NAMES:
        return False
    return _known_word(word, suffix=False)


_DE_MARKERS = frozenset("""der die das den dem des ein eine einen einem einer und oder nicht mit auf für von im zum zur
am bei auch wird werden wurde wurden sind ist war aus nach über durch wie dass sich als an um nur noch dann wenn
aber haben hat kann können soll sollen mehr sehr gut""".split())
_EN_MARKERS = frozenset("""the and or not with on for of in to at by is are was were be been that this these those it
its as from have has can will would should more very good which what when then than but also""".split())
_WORD_RE = re.compile(r"[^\W\d_]+")


_GERMAN_MIN_WORDS = 30
_GERMAN_SHARE = 0.08


@patterns.text_cache()
def _german_text(text: str) -> bool:
    """The language of a text is German: it has a document's length (30 words) and its small German words are 8 in 100
    of its words and twice as many as its small English words. A snippet of a few words says nothing of its language.
    Every German noun is capitalised, so a capital says less there than in an English text."""
    words = _WORD_RE.findall(text[:200_000])
    if len(words) < _GERMAN_MIN_WORDS:
        return False
    de = en = 0
    for w in words:
        if w.islower():
            de += w in _DE_MARKERS
            en += w in _EN_MARKERS
    return de >= _GERMAN_SHARE * len(words) and de > 2 * en


_ORG_OPENERS = ("stadt", "landkreis", "gemeinde", "kreis", "land", "bezirk", "universität", "hochschule", "klinikum",
                "sparkasse", "stadtwerke", "firma", "fa.", "unternehmen", "verein", "verband", "stiftung")
"""A word that opens the name of an organisation (Stadt Musterhausen): the run is a company, not a person."""


def _german_noun_run(text: str, a: int, b: int) -> bool:
    """A run of capitalised words in a German text that has no first name of rules/first-names.txt in it: nouns in a
    row, no name (B-090). A run that an organisation word opens (Stadt X, Landkreis X) is still a name."""
    words = [w.casefold() for w in text[a:b].split()]
    return (_german_text(text) and bool(words) and words[0] not in _ORG_OPENERS
            and not any(w in _FIRST_NAMES for w in _WORD_RE.findall(text[a:b].casefold())))


_VENDOR_WORDS = frozenset(w for line in _word_lists.load_plain(patterns.RULES_DIR / "vendor-names.txt")
                          for w in re.split(r"[\s-]+", line) if w)
"""The words of the vendor and product names of rules/vendor-names.txt, case folded."""


def _dictionary_word(word: str) -> bool:
    """A word of the German or English dictionary lists (rules/known-words-de.txt, known-words.txt, common-words.txt),
    a product or vendor name (rules/vendor-names.txt, source-platforms.txt, tech-terms.txt): a learned form never
    matches one in any case. A first name of the list is not one for this purpose (Peter, Michael, Jan)."""
    low = word.casefold().strip(".,;:!?()[]\"'")
    if not low or low in _FIRST_NAMES:
        return False
    return (low in _GERMAN_KNOWN or low in _CORPUS or low in _COMMON_WORDS or low in _VENDOR_WORDS
            or low in _SOURCE_PLATFORM_WORDS or low in _TECH_SINGLE or _contraction(low, _dictionary_word))


_ROLE_SUFFIXES = ("leiter", "leiterin", "manager", "managerin", "berater", "beraterin", "architekt", "architektin",
                  "ingenieur", "ingenieurin", "entwickler", "entwicklerin", "experte", "expertin", "spezialist",
                  "spezialistin", "beauftragter", "beauftragte", "verantwortlicher", "verantwortliche",
                  "koordinator", "koordinatorin", "assistent", "assistentin", "referent", "referentin",
                  "administrator", "administratorin", "techniker", "technikerin", "sachbearbeiter",
                  "sachbearbeiterin", "vorstand", "direktor", "direktorin", "inhaber", "inhaberin", "consultant",
                  "engineer", "developer", "officer", "director", "owner", "lead", "head")


def _role_shape(low: str) -> bool:
    """A German or English compound role word (Teamleiterin, Abteilungsleiter, Projektmanager, Cloud-Architekt)."""
    low = low.replace("-", "")
    return len(low) >= 9 and any(low.endswith(x) and len(low) > len(x) + 2 for x in _ROLE_SUFFIXES)


# the names of the later families this one calls; they import this module, so these come after its own
from awb.intake.wipe.proposed import _SYSTEM_USERS  # noqa: E402
from awb.intake.wipe.runstate import _CORPUS, _VOCAB  # noqa: E402
from awb.intake.wipe import runstate as _runstate  # noqa: E402  (bind rebinds _RUN_EXEMPT there)
