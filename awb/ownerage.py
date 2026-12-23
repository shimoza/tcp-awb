"""What becomes of a question to the owner that he does not answer (his word of 2026-12-23).

"60 questions wait for you" were confirmations of one or two weeks ago. An owner item of an OPEN.md of a project, or
(with DECISIONS_AGE) an open decision of build/OPEN.md, that is older than DAYS days leaves the list and the count of what waits on him:

- "default": the item names a default and neither the question nor the default speaks of an act that cannot be taken
  back. The default is in force: a statement that the session goes on with it. Nothing is ever carried out because
  of the age of an item: no module acts on this state, it is shown and told only;
- "parked": the item names no default, or it speaks of such an act (IRREVERSIBLE: delete, send, put, publish, pay,
  order, rotate, revoke, a change in a cloud). It needs his word when it matters and its default is never said to be
  taken. In doubt an item is parked.

An important item never ages, whatever its date and its default (`important`): a resource that costs money and still
lives (the facts of awb/liveres.py first, a word list second), an answer to a customer or partner, a date or a
deadline, security or rights, the deletion of data. In doubt an item is important.

The state is derived, nothing is written into an OPEN.md. The age counts from the date the item starts with (for a
decision: the date in its first characters). It starts again when the item changes or he brings it back
(`awb owner status --unpark`): the wait history (awb/ownerwaits.py) knows both. An item whose date is not known does
not age here; the older rule of ownerwaits.PARK_DAYS stays for it. Only questions age: a failed unit, a failed delete
of a lab run, a login, a tenant in write mode, a held import and a dev ask are items of other kinds.
"""
from __future__ import annotations

import datetime as dt
import re

DAYS = 14
"""The one setting: an owner item with a date that he has not answered for this many days stops waiting on him."""
DECISIONS_AGE = False
"""Whether an open decision of build/OPEN.md ages as an owner item of a project does. Built and off:
tests/test_owner_build_decisions_1222.py pins a decision of 18 days in his list, and a test changes on his word only."""
DEFAULT, PARKED = "default", "parked"
STATES = (DEFAULT, PARKED)

_STATED = re.compile(r"^(?:\[ \]\s*)?([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9-])")
_ISO = re.compile(r"(?<![0-9-])([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9-])")


def _words(*parts: str) -> re.Pattern:
    return re.compile(r"(?<![\w])(?:%s)" % "|".join(parts), re.IGNORECASE)


# A stem ends in \w*: English, German and Russian forms of one act. A wrong hit parks an item or keeps it on the
# list, a missed one would call a default taken that is not: so the lists are wide.
_DELETE = (r"delet\w*", r"remov\w*", r"wip(?:e|es|ed|ing)\b", r"purg\w*", r"destroy\w*", r"eras\w*",
           r"drop(?:s|ped|ping)?\b", r"clean(?:s|ed)?[ -]?up\b", r"l[öo]e?sch\w*", r"gel[öo]e?scht\w*", r"entfern\w*",
           r"vernicht\w*", r"удал\w*", r"стер[еёлт]\w*", r"стира\w*", r"уничтож\w*", r"снес\w*", r"очист\w*")
_ACTS = (r"send(?:s|ing)?\b", r"sent\b", r"put(?:s|ting)?\b", r"publish\w*", r"releas\w*", r"pay(?:s|ing|ment\w*)?\b",
         r"paid\b", r"(?<!in )order(?:s|ed|ing)?\b", r"buy\w*", r"bought\b", r"purchas\w*", r"book(?:s|ed|ing)?\b",
         r"rotat\w*", r"revok\w*", r"grant\w*", r"mail(?:s|ed|ing)\b", r"forward(?:s|ed|ing)?\b", r"upload\w*",
         r"shar(?:e|es|ed|ing)\b", r"push(?:es|ed|ing)?\b", r"deploy\w*", r"merg\w*", r"cancel\w*", r"terminat\w*",
         r"creat\w*", r"rebuil\w*", r"resiz\w*", r"scal(?:e|es|ed|ing)\b", r"appl(?:y|ies|ied)\b", r"lab run\w*",
         r"stop(?:s|ped|ping)?\b", r"start(?:s|ed|ing)?\b", r"restart\w*", r"reboot\w*", r"shut\w*",
         r"enabl\w*", r"disabl\w*", r"switch\w*", r"migrat\w*", r"clos(?:e|es|ed|ing)\b",
         r"(?:ver|ab|zu)?send(?:en|e|et)\b", r"(?:ver|ab|zu)?(?:ge)?sandt\w*", r"(?:ver|ab)?(?:ge)?schick\w*",
         r"ver[öo]e?ffentlich\w*", r"frei(?:geb|gab|gegeb)\w*", r"bestell\w*", r"(?:be)?zahl(?:en|t|ung\w*)\b",
         r"(?:ge)?kauf\w*", r"rotier\w*", r"widerruf\w*", r"k[üu]e?ndig\w*", r"hochlad\w*", r"hochgelad\w*",
         r"teilen\b", r"weiterleit\w*", r"anleg\w*", r"stopp\w*", r"starten\b", r"abschalt\w*", r"einschalt\w*",
         r"отправ\w*", r"посла\w*", r"посыла\w*", r"вы[сш]ла\w*", r"высыла\w*", r"пошл\w*", r"публик\w*", r"опублик\w*",
         r"выпус\w*", r"релиз\w*", r"о?плат\w*", r"заказ(?!чик)\w*", r"куп(?:и|л)\w*", r"покуп\w*", r"ротац\w*",
         r"ротир\w*", r"отозв\w*", r"отзыв\w*", r"загруз\w*", r"выл[ао]ж\w*", r"созда\w*", r"останов\w*", r"запус\w*",
         r"выключ\w*", r"включ\w*", r"перезапус\w*", r"переда[тйл]\w*")
IRREVERSIBLE = _words(*_DELETE, *_ACTS)
"""An act that cannot be taken back, costs money, leaves the host or changes a cloud or rights."""

_DELETION = _words(*_DELETE)
_SECURITY = _words(r"secur\w*", r"passwor\w*", r"secrets?\b", r"credential\w*", r"certificat\w*", r"tokens?\b",
                   r"(?:access |private |ssh |api )?keys?\b", r"permission\w*", r"rights?\b", r"roles?\b", r"access\b",
                   r"grant\w*", r"revok\w*", r"rotat\w*", r"log[ -]?ins?\b", r"[2m]fa\b", r"firewall\w*", r"leak\w*",
                   r"expos(?:e|es|ed|ure)\b", r"allow ?list\w*", r"sicherheit\w*", r"passw[öo]rt\w*", r"schl[üu]ssel\w*",
                   r"zertifikat\w*", r"berechtig\w*", r"zugriff\w*", r"zugang\w*", r"rechte\b", r"безопасн\w*",
                   r"парол\w*", r"секрет\w*", r"ключ(?:а|и|ей|ом|у|е)?\b", r"сертификат\w*", r"прав(?:а|о|ам)?\b",
                   r"доступ\w*", r"утеч\w*")
_OPEN_TO_ALL = re.compile(r"0\.0\.0\.0/0")
_CUSTOMER = _words(r"customer\w*", r"client(?:'?s)?\b", r"partner\w*", r"kunde\w*", r"auftraggeber\w*", r"клиент\w*",
                   r"заказчик\w*", r"партн[её]р\w*", r"(?:CUST|PART)-[A-Z0-9]{4}")
_ANSWER = _words(r"answer\w*", r"repl(?:y|ies|ied)\b", r"e?-?mails?\b", r"send\w*", r"sent\b", r"offer\w*",
                 r"proposal\w*", r"calls?\b", r"meetings?\b", r"session with\b", r"ask(?:s|ed)?\b", r"letters?\b",
                 r"invit\w*", r"promis\w*", r"wait\w*", r"stated? to\b", r"put\b", r"antwort\w*", r"angebot\w*", r"termin\w*",
                 r"schick\w*", r"schreib\w*", r"gespr[äa]ch\w*", r"frag\w*", r"ответ\w*", r"письм\w*", r"отправ\w*",
                 r"предлож\w*", r"встреч\w*", r"созвон\w*", r"спрос\w*", r"жд[её]\w*")
_DAY_NAME = (r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|"
             r"понедельник\w*|вторник\w*|сред[аыу]|четверг\w*|пятниц\w*|january|february|march|april|may|june|july|"
             r"august|september|october|november|december|januar|februar|märz|mai|juni|juli|oktober|dezember|"
             r"январ\w*|феврал\w*|март\w*|апрел\w*|ма[яй]|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*")
_DEADLINE = _words(r"deadlines?\b", r"due\b", r"expir\w*", r"frist\w*", r"f[äa]e?llig\w*", r"l[äa]uft ab\b", r"срок\w*",
                   r"дедлайн\w*", r"истека\w*", r"next (?:week|month)\b", r"tomorrow\b", r"n[äa]chste[nr]? (?:woche|monat)\b",
                   r"morgen\b", r"на следующей неделе", r"завтра\b", r"end of (?:the )?(?:week|month|year)\b",
                   r"(?:by|until|till|before|bis|vor|до|к)\s+(?:(?:the|zum|den)\s+)?"
                   r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}\.[0-9]{1,2}\.|(?:%s)\b)" % _DAY_NAME)
RESOURCE = _words(r"servers?\b", r"vms?\b", r"virtual machines?\b", r"machines?\b", r"instances?\b", r"disks?\b",
                  r"volumes?\b", r"e(?:cs|vs|ip|lb)s?\b", r"(?:elastic|public) ips?\b", r"load ?balancers?\b", r"rds\b",
                  r"databases?\b", r"buckets?\b", r"stands?\b", r"clusters?\b", r"nat gateways?\b", r"vaults?\b",
                  r"backups?\b", r"lab runs?\b", r"bills?\b", r"billed\b", r"maschinen?\b", r"(?:fest)?platten?\b",
                  r"datenbank\w*", r"сервер\w*", r"машин\w*", r"диск\w*", r"бакет\w*", r"баз[аыуе] данных", r"стенд\w*",
                  r"кластер\w*", r"балансир\w*")
"""The second way to a resource that costs money: a word beside one of KEEP_OR_STOP, and only while something of the
project lives. Alone it says nothing: half of the questions of a project with a stand name a server."""
KEEP_OR_STOP = _words(r"keep\w*", r"kept\b", r"stays?\b", r"stop\w*", r"delet\w*", r"remov\w*", r"bills?\b", r"billed\b",
                      r"billing\b", r"costs?\b", r"runs\b", r"running\b", r"shut\w*", r"behalt\w*", r"bleib\w*",
                      r"l[öo]e?sch\w*", r"kost\w*", r"остав\w*", r"останов\w*", r"удал\w*", r"сто[ия]\w*", r"работа\w*")


def body(text: str) -> str:
    """The item without the date it starts with and without the marks of Markdown."""
    text = " ".join((text or "").replace("**", "").replace("`", "").split())
    return _STATED.sub("", text, count=1)


def stated_day(text: str) -> dt.date | None:
    """The date an owner item starts with (`2026-12-06 owner: ...`), None without one."""
    m = _STATED.match(" ".join((text or "").replace("**", "").split()))
    try:
        return dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def important(text: str, today: dt.date, resource: bool = False, lives: bool | None = None) -> str:
    """Why an item is important, "" when it is not. RESOURCE: the facts say that it names a resource that costs
    money and lives. LIVES: whether anything of the project does (None: not known, which counts as yes); without a
    living resource the resource words say nothing."""
    said = body(text)
    if resource or (lives is not False and RESOURCE.search(said) and KEEP_OR_STOP.search(said)):
        return "resource"
    if _CUSTOMER.search(said) and _ANSWER.search(said):
        return "customer"
    if _DELETION.search(said):
        return "deletion"
    if _SECURITY.search(said) or _OPEN_TO_ALL.search(said):
        return "security"
    if _DEADLINE.search(said) or any(_later(d, today) for d in _ISO.findall(said)):
        return "deadline"
    return ""


def _later(day: str, today: dt.date) -> bool:
    try:
        return dt.date.fromisoformat(day) >= today
    except ValueError:
        return False


def state_of(text: str, has_default: bool) -> str:
    """What an item is once it is old: DEFAULT, or PARKED without a default or with an irreversible act in it."""
    return DEFAULT if has_default and not IRREVERSIBLE.search(body(text)) else PARKED


def since(start: dt.datetime | None, now: dt.datetime) -> dt.date | None:
    """The day an item that waits since START stopped waiting on him, None while it is younger or has no date."""
    if start is None or now - start < dt.timedelta(days=DAYS):
        return None
    from awb import when

    return when.today(start + dt.timedelta(days=DAYS))


def midnight(day: dt.date) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- a project on its own side


def of_project(p, code: str, text: str, now: dt.datetime | None = None) -> dict[str, tuple[str, dt.date]]:
    """{digest of the item: (state, since)} of the aged owner items in TEXT, the OPEN.md of project CODE, for a reader
    that has no wait history (a session of the project, `awb open sweep`, `awb projects open`). The list the
    owner's hourly record leaves on the shared side answers; a list that is too old answers nothing, and only where
    none was ever written the date of the item answers alone. Items he answered are left out. Never raises."""
    from awb import liveres, owneranswer, ownerwaits, projects

    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        items = {owneranswer.item_hash(i): i for i in projects._owner_items(text)}
        for digest in owneranswer.answered(p, code):
            items.pop(digest, None)
        listed = ownerwaits.read_aged(p, now)
        if listed is not None:
            mine = listed.get(code, {})
            return {d: mine[d] for d in items if d in mine}
        out, live = {}, None
        for digest, item in items.items():
            day = stated_day(item)
            gone = since(midnight(day), now) if day else None
            if gone is None:
                continue
            if live is None:
                live = liveres.World(p, now).of(code)
            if not important(item, now.date(), bool(liveres.named(item, live or [])), None if live is None else bool(live)):
                out[digest] = (state_of(item, owneranswer.default_of(item) is not None), gone)
        return out
    except Exception:
        return {}


SHOWN = 8
DEFAULT_CHARS = 90


def session_lines(p, code: str, text: str, now: dt.datetime | None = None) -> list[str]:
    """What the start of a session says about the aged items of its own OPEN.md: the defaults in force, so that it
    goes on with them and does not ask him again, and the parked ones it never carries out by itself."""
    from awb import owneranswer, projects

    aged = of_project(p, code, text, now)
    if not aged:
        return []
    found = projects._owner_items(text)
    names = dict(zip(map(owneranswer.item_hash, found), zip(owneranswer.handles(code, found), found)))
    out = []
    force = [(aged[d][1], *names[d]) for d in aged if aged[d][0] == DEFAULT]
    held = [names[d][0] for d in aged if aged[d][0] == PARKED]
    if force:
        said = []
        for day, name, item in sorted(force)[:SHOWN]:
            chosen = projects._plain(owneranswer.default_of(item) or "")
            chosen = chosen if len(chosen) <= DEFAULT_CHARS else chosen[:DEFAULT_CHARS - 3].rstrip() + "..."
            said.append("%s since %s: %s" % (name, day, chosen))
        more = len(force) - len(said)
        out.append("defaults in force (the owner did not answer in %d days): go on with them and do not ask him again; "
                   "%s%s" % (DAYS, "; ".join(said), "; and %d more" % more if more else ""))
    if held:
        out.append("parked owner items (%s%s): they need his word when it matters. Never carry one out by yourself, "
                   "its default is not taken" % (", ".join(sorted(held)[:SHOWN]),
                                                 " and %d more" % (len(held) - SHOWN) if len(held) > SHOWN else ""))
    return out
