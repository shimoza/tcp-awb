"""What becomes of a question to the owner that he does not answer (his word of 2026-12-23).

"60 questions wait for you" were confirmations of one or two weeks ago. An owner item of an OPEN.md of a project, or
(with DECISIONS_AGE) an open decision of build/OPEN.md, that is older than DAYS days leaves the list and the count of what waits on him:

- "default": the item names a default and neither the question nor the default speaks of an act that cannot be taken
  back. The default is in force: a statement that the session goes on with it. Nothing is ever carried out because
  of the age of an item: no module acts on this state, it is shown and told only;
- "parked": the item names no default, or it speaks of such an act (IRREVERSIBLE: delete, send, put, publish, pay,
  order, rotate, revoke, a change in a cloud). It needs his word when it matters and its default is never said to be
  taken. In doubt an item is parked.

An important item never ages, and it is important only by a fact of today (his second word of 2026-12-23), never by a
word in its text:

- it names a resource that lives and bills now (awb/liveres.py): such items merge into the one money line of the project;
- it names a day that is today or at most NEAR_DAYS days away (`near_day`);
- it names an answer to a customer that lies as a file in the project (`names_answer`), while it is not older than
  ANSWER_DAYS days: one line per project.

What the owner status knows from its own checks (a tenant in write mode, a lapsed login, a failed delete) is no question
and never ages either. In doubt an item is NOT important: it is parked, and nothing is carried out by that.

The state is derived, nothing is written into an OPEN.md. The age counts from the date the item starts with (for a
decision: the date in its first characters), and never from before his list first showed it. It starts again when the item changes or he brings it back
(`awb owner status --unpark`): the wait history (awb/ownerwaits.py) knows both. An item whose date is not known does
not age here; the older rule of ownerwaits.PARK_DAYS stays for it. Only questions age: a failed unit, a failed delete
of a lab run, a login, a tenant in write mode, a held import and a dev ask are items of other kinds.
"""
from __future__ import annotations

import datetime as dt
import re

DAYS = 14
"""The one setting: an owner item with a date that he has not answered for this many days stops waiting on him."""
NEAR_DAYS = 14
ANSWER_DAYS = 30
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

_RIGHTS = _words(r"secur\w*", r"passwor\w*", r"secrets?\b", r"credential\w*", r"certificat\w*", r"tokens?\b",
                   r"(?:access |private |ssh |api )?keys?\b", r"permission\w*", r"rights?\b", r"roles?\b", r"access\b",
                   r"grant\w*", r"revok\w*", r"rotat\w*", r"log[ -]?ins?\b", r"[2m]fa\b", r"firewall\w*", r"leak\w*",
                   r"expos(?:e|es|ed|ure)\b", r"allow ?list\w*", r"sicherheit\w*", r"passw[öo]rt\w*", r"schl[üu]ssel\w*",
                   r"zertifikat\w*", r"berechtig\w*", r"zugriff\w*", r"zugang\w*", r"rechte\b", r"безопасн\w*",
                   r"парол\w*", r"секрет\w*", r"ключ(?:а|и|ей|ом|у|е)?\b", r"сертификат\w*", r"прав(?:а|о|ам)?\b",
                   r"доступ\w*", r"утеч\w*")
_OPEN_TO_ALL = re.compile(r"0\.0\.0\.0/0")
_GERMAN_DAY = re.compile(r"(?<![0-9.])([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{4})(?![0-9])")
_ANSWER_FILE = re.compile(r"(?<![\w/.-])(?:deliverables|emails|mails?|notes/mails?)/[\w./-]*[\w-]")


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


def near_day(text: str, today: dt.date) -> dt.date | None:
    """The first day an item names that is today or at most NEAR_DAYS days away; the date it starts with is its age and
    no deadline. A date inside a handle (`2026-12-19-tcp-q7m4-1`) is none."""
    said, days = body(text), []
    for d in _ISO.findall(said):
        days.append(d)
    for d, m, y in _GERMAN_DAY.findall(said):
        days.append("%s-%02d-%02d" % (y, int(m), int(d)))
    out = []
    for d in days:
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:
            continue
        if 0 <= (day - today).days <= NEAR_DAYS:
            out.append(day)
    return min(out, default=None)


def names_answer(text: str, root) -> bool:
    """Whether an item names an answer that lies in the project folder ROOT: a file or folder under deliverables/ or
    the mail folders. The caller knows that the project has a customer."""
    from pathlib import Path

    for name in _ANSWER_FILE.findall(body(text)):
        path = Path(root) / name.rstrip(".")
        try:
            if ".." not in path.parts and not path.is_symlink() and path.exists():
                return True
        except OSError:
            continue
    return False


def state_of(text: str, has_default: bool) -> str:
    """What an item is once it is old: DEFAULT, or PARKED without a default, with an irreversible act or with a right,
    a key or a login in it."""
    return DEFAULT if has_default and not IRREVERSIBLE.search(body(text)) \
        and not _RIGHTS.search(body(text)) and not _OPEN_TO_ALL.search(body(text)) else PARKED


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
            if not near_day(item, now.date()) and not liveres.named(item, live):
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
