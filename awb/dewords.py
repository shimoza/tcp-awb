"""The local German word list of the wipe (D-W1, the owner's word of 2026-11-29): `awb rules build-de-words`.

The hand list rules/known-words-de.txt holds about 1 300 words. Every large German list carries a GPL or share-alike
licence, so the owner allowed one only as a LOCAL file of this host that never enters the repository: the words of
the hunspell de_DE dictionary (igerman98, GPLv2/GPLv3, the Debian package hunspell-de-de), expanded with its affix
rules by the standard library (`expand`), filtered as a leak guard and written to LOCAL_FILE (default
/etc/awb/rules-local/de-words.txt, root 644 in a 755 folder: the work user reads it, nothing writes it but root).
AWB_DE_WORDS names another path (the tests, the measure); an empty value turns the list off.

The leak guard (`keep`): a form is dropped when it is a first name of rules/first-names.txt, one of the common
German surnames of SURNAMES (Müller, Keller, Schneider: a noun that is also a common surname stays out), when it
ends in a part of a surname or a place name (the `_NAME_TAILS` of the wipe: berg, mann, stein, hausen, stadt) or
opens with a part of a place name (`_NAME_HEADS`: Nord, Ober, Neu), and when its entry carries the mark of a proper
name. igerman98 has no proper-name flag; the mark here is the shape of one: a capitalised entry whose only
suffix flag is the genitive -s (Berlin/Sm), so no plural and no derived form. Only capitalised entries (the nouns) are read: a lower-case verb or adjective form looks like a surname
too often and the hand list carries the ones a text needs. A word with a noun ending that the
wipe already knows by its shape (-ung, -heit, -keit, -schaft, -tion, -ität) keeps an opening part of a place name
(Neuinstallation, Unterstützung).

The file starts with header lines (`# key: value`): the marker MARKER that makes the commit gate refuse it, the
source, the version of the dictionary, the build date and the word count. `status` reads them for the console.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

LOCAL_FILE = Path("/etc/awb/rules-local/de-words.txt")
ENV = "AWB_DE_WORDS"
DIC = Path("/usr/share/hunspell/de_DE.dic")
AFF = Path("/usr/share/hunspell/de_DE.aff")
MARKER = "# awb-local-rules: de-words (GPL or share-alike, never committed)"
"""The first line of the file; the commit gate refuses every file that carries it (class local-licence)."""
TALK_MARK = "#t "
"""A line of the file that only the rules of a talk read; every other reader takes it for a comment."""
RU_DIC, RU_AFF = Path("/usr/share/hunspell/ru_RU.dic"), Path("/usr/share/hunspell/ru_RU.aff")
RU_STEM, RU_RULE = "#r ", "#R "
"""Lines of the Russian part of the same file: an entry `stem/flags` in small letters, a suffix rule `FLAG strip add cond`."""
MIN_LEN = 4

SURNAMES = frozenset(w.casefold() for w in """
Müller Schmidt Schneider Fischer Weber Meyer Wagner Becker Schulz Hoffmann Schäfer Koch Bauer Richter Klein Wolf
Schröder Neumann Schwarz Zimmermann Braun Krüger Hofmann Hartmann Lange Schmitt Werner Schmitz Krause Meier Lehmann
Schmid Schulze Maier Köhler Herrmann König Walter Mayer Huber Kaiser Fuchs Peters Lang Scholz Möller Weiß Jung Hahn
Schubert Vogel Friedrich Keller Günther Frank Berger Winkler Roth Beck Lorenz Baumann Franke Albrecht Schuster Simon
Ludwig Böhm Winter Kraus Martin Schumacher Krämer Vogt Stein Jäger Otto Sommer Groß Seidel Heinrich Brandt Haas
Schreiber Graf Schulte Dietrich Ziegler Kuhn Kühn Pohl Engel Horn Busch Bergmann Thomas Voigt Sauer Arnold Wolff
Pfeiffer Kellner Metzger Maurer Herzog Brenner Hirsch Fleischer Kramer Gärtner Wirth Hess Hesse Ernst Sander Kunz
Wendt Böttcher Hauser Lindner Seifert Kurz Stark Fröhlich Busse Vetter Pfeifer Bach Ebert Kolb Fink Marx Paul
""".split())
"""Common German surnames (the head of the published frequency lists of German family names): a dictionary noun
that is also one of them stays out of the list, so that `Ort: Serverraum Keller` still reads Keller as a name."""

_NOUN_ENDINGS = ("ung", "ungen", "heit", "heiten", "keit", "keiten", "schaft", "schaften", "tion", "tionen", "ität",
                 "itäten")
_GENITIVE_ONLY = frozenset("S")
"""A capitalised entry whose suffix flags are these alone has the shape of a proper name (Berlin/Sm)."""
_WORD_RE = re.compile(r"[a-zäöüß]+")
_TAIL_ENDINGS = ("", "e", "en", "n", "s", "es", "er", "ern")


class DeWordsError(Exception):
    pass


# --------------------------------------------------------------------------- the affix file


@dataclass(frozen=True)
class Rule:
    strip: str
    add: str
    cont: str
    cond: "re.Pattern[str]"


@dataclass
class Affix:
    kind: str      # PFX or SFX
    cross: bool
    rules: list


@dataclass
class Aff:
    affixes: dict
    needaffix: str = ""
    onlyincompound: str = ""
    forbidden: str = ""
    version: str = ""


def parse_aff(text: str) -> Aff:
    """The PFX and SFX classes of a hunspell affix file with single-letter flags, and the flags that change
    whether a stem is a word alone (NEEDAFFIX, ONLYINCOMPOUND, FORBIDDENWORD)."""
    aff = Aff(affixes={})
    m = re.search(r"(?m)^#\s*Version:\s*(\S+)", text)
    aff.version = m.group(1) if m else ""
    for raw in text.splitlines():
        parts = raw.split()
        if not parts or parts[0].startswith("#"):
            continue
        key = parts[0]
        if key == "NEEDAFFIX" and len(parts) > 1:
            aff.needaffix = parts[1]
        elif key == "ONLYINCOMPOUND" and len(parts) > 1:
            aff.onlyincompound = parts[1]
        elif key == "FORBIDDENWORD" and len(parts) > 1:
            aff.forbidden = parts[1]
        elif key in ("PFX", "SFX") and len(parts) >= 4:
            flag = parts[1]
            if flag not in aff.affixes and parts[2] in ("Y", "N") and parts[3].isdigit():
                aff.affixes[flag] = Affix(key, parts[2] == "Y", [])
                continue
            if len(parts) < 5 or flag not in aff.affixes:
                continue
            strip = "" if parts[2] == "0" else parts[2]
            add, _, cont = parts[3].partition("/")
            add = "" if add == "0" else add
            cond = parts[4]
            pattern = ("^" + cond) if key == "PFX" else (cond + "$")
            try:
                cre = re.compile("" if cond == "." else pattern)
            except re.error:
                continue
            aff.affixes[flag].rules.append(Rule(strip, add, cont, cre))
    return aff


def _apply(rule: Rule, kind: str, word: str) -> str | None:
    if kind == "SFX":
        if rule.strip and not word.endswith(rule.strip):
            return None
        if not rule.cond.search(word):
            return None
        return (word[:-len(rule.strip)] if rule.strip else word) + rule.add
    if rule.strip and not word.startswith(rule.strip):
        return None
    if not rule.cond.search(word):
        return None
    return rule.add + word[len(rule.strip):]


def expand(stem: str, flags: str, aff: Aff) -> set[str]:
    """Every form of one entry: the stem itself (unless it needs an affix or lives only in compounds), each
    suffix and prefix, and a prefix on a suffixed form where both classes allow the cross product. A form whose
    affix marks it as a compound piece only is left out."""
    if aff.forbidden and aff.forbidden in flags:
        return set()
    if aff.onlyincompound and aff.onlyincompound in flags:
        return set()
    out: set[str] = set()
    if not (aff.needaffix and aff.needaffix in flags):
        out.add(stem)
    suffixed: list[tuple[str, bool]] = []
    for f in flags:
        a = aff.affixes.get(f)
        if a is None or a.kind != "SFX":
            continue
        for r in a.rules:
            if aff.onlyincompound and aff.onlyincompound in r.cont:
                continue
            w = _apply(r, "SFX", stem)
            if w:
                out.add(w)
                suffixed.append((w, a.cross))
    for f in flags:
        a = aff.affixes.get(f)
        if a is None or a.kind != "PFX":
            continue
        for r in a.rules:
            if aff.onlyincompound and aff.onlyincompound in r.cont:
                continue
            w = _apply(r, "PFX", stem)
            if w:
                out.add(w)
            if a.cross:
                for s, cross in suffixed:
                    if cross:
                        w = _apply(r, "PFX", s)
                        if w:
                            out.add(w)
    return out


# --------------------------------------------------------------------------- the leak guard


def _guards():
    from awb.intake.wipe import lexicon
    return lexicon._FIRST_NAMES, lexicon._NAME_TAILS, lexicon._NAME_HEADS


def proper_shape(stem: str, flags: str, aff: Aff) -> bool:
    """The entry has the shape of a proper name: a capital and no suffix flag but the genitive -s."""
    if not stem[:1].isupper():
        return False
    sfx = {f for f in flags if f in aff.affixes and aff.affixes[f].kind == "SFX"}
    return sfx <= _GENITIVE_ONLY


def keep(low: str, first_names, tails, heads) -> bool:
    """A case-folded form stays in the list: letters only, four or more, no first name, no common surname, no
    surname or place tail (also with a plural or genitive ending), no place head (unless a noun ending the wipe
    knows by its shape follows). `tails` is the set `tail_forms` gives."""
    if len(low) < MIN_LEN or not _WORD_RE.fullmatch(low):
        return False
    if low in first_names or low in SURNAMES or low in heads:
        return False
    if any(low[i:] in tails for i in range(len(low) - 1)):
        return False
    if not low.endswith(_NOUN_ENDINGS) and any(low[:i] in heads for i in range(2, min(len(low), 8) + 1)):
        return False
    return True


def tail_forms(tails) -> frozenset[str]:
    """Each surname or place tail alone and with the endings a plural or a genitive puts on it."""
    return frozenset(t + k for t in tails for k in _TAIL_ENDINGS)


def build_words(dic_text: str, aff: Aff) -> tuple[set[str], dict]:
    """The case-folded words of a dictionary after the leak guard, and the counts per reason."""
    first_names, tails, heads = _guards()
    tails = tail_forms(tails)
    words: set[str] = set()
    counts = {"entries": 0, "proper": 0, "forms": 0, "dropped": 0}
    lines = dic_text.splitlines()
    if lines and lines[0].strip().isdigit():
        lines = lines[1:]
    for raw in lines:
        if not raw.strip() or raw[:1] in "\t #":
            continue
        entry = raw.split()[0]
        stem, _, flags = entry.partition("/")
        if not stem:
            continue
        counts["entries"] += 1
        if proper_shape(stem, flags, aff):
            counts["proper"] += 1
            continue
        if not stem[:1].isupper():
            counts["dropped"] += 1   # nouns only: a verb or adjective form (grabbel, kling) brings risk and no gain
            continue
        if stem.casefold() in first_names or stem.casefold() in SURNAMES:
            counts["dropped"] += 1   # every form of a first name or a common surname goes (Achims, Kellers)
            continue
        for form in expand(stem, flags, aff):
            counts["forms"] += 1
            low = form.casefold()
            if keep(low, first_names, tails, heads):
                words.add(low)
            else:
                counts["dropped"] += 1
    return words, counts


def talk_words(dic_text: str, aff: Aff, words: set[str]) -> set[str]:
    """The forms the list leaves out that are words all the same: nouns with the tail of a surname or a place (Strom,
    Schreibtisch) and every verb and adjective form. Only the rules of a talk read them (awb/intake/wipe/talk.py),
    which ask whether a word is a word; no first name, no common surname and no proper name is one of them."""
    first_names, _, _ = _guards()
    out: set[str] = set()
    for raw in dic_text.splitlines()[1:]:
        if not raw.strip() or raw[:1] in "\t #":
            continue
        stem, _, flags = raw.split()[0].partition("/")
        low = stem.casefold()
        if not stem or proper_shape(stem, flags, aff) or (
                stem[:1].isupper() and (low in first_names or low in SURNAMES)):
            continue
        for form in {f.casefold() for f in expand(stem, flags, aff)}:
            if len(form) >= 3 and _WORD_RE.fullmatch(form) and form not in words and form not in first_names \
                    and form not in SURNAMES:
                out.add(form)
    return out


class Russian:
    """The Russian dictionary as its entries and suffix rules: `word in Russian` takes the ending off and asks for
    the entry. All forms written out would be some 40 MB."""

    def __init__(self, entries, rules):
        self.entries: dict[str, str] = {}
        for stem, flags in entries:
            stem = stem.replace("ё", "е")
            self.entries[stem] = self.entries.get(stem, "") + flags
        self.rules: dict[str, list] = {}
        for flag, strip, add, cond in rules:
            self.rules.setdefault(add.replace("ё", "е"), []).append(
                (flag, strip.replace("ё", "е"), re.compile("" if cond == "." else "(?:%s)$" % cond.replace("ё", "е"))))
        self.longest = max((len(a) for a in self.rules), default=0)

    def __contains__(self, word: str) -> bool:
        word = word.casefold().replace("ё", "е")
        if word in self.entries:
            return True
        for n in range(min(self.longest, len(word) - 1) + 1):
            for flag, strip, cond in self.rules.get(word[len(word) - n:], ()):
                stem = word[:len(word) - n] + strip
                if flag in self.entries.get(stem, "") and cond.search(stem):
                    return True
        return False

    def __bool__(self) -> bool:
        return bool(self.entries)


def russian_lines(dic: Path, aff: Path) -> list[str]:
    """The lines of the Russian dictionary for the local file; an entry with a capital is a proper name and stays out.
    Nothing without the dictionary: it is optional (hunspell-ru)."""
    try:
        dic_text, aff_text = dic.read_text(encoding="utf-8"), aff.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for raw in dic_text.splitlines()[1:]:
        entry = raw.split()[0] if raw.strip() else ""
        stem = entry.partition("/")[0]
        if len(stem) >= 2 and stem == stem.lower() and re.fullmatch(r"[а-яё-]+", stem):
            out.append(RU_STEM + entry)
    for raw in aff_text.splitlines():
        parts = raw.split()
        if len(parts) >= 5 and parts[0] == "SFX":
            strip, add = ("" if x == "0" else x for x in (parts[2], parts[3].partition("/")[0]))
            out.append(RU_RULE + "\t".join((parts[1], strip, add, parts[4])))
    return out


def load_russian(path: Path | None = None) -> Russian:
    """The Russian part of the local file; empty for a missing file and for one built without hunspell-ru."""
    path = path if path is not None else local_path()
    try:
        text = path.read_text(encoding="utf-8") if path is not None else ""
    except OSError:
        text = ""
    entries, rules = [], []
    if text.startswith(MARKER):
        for line in text.splitlines():
            if line.startswith(RU_STEM):
                stem, _, flags = line[len(RU_STEM):].partition("/")
                entries.append((stem, flags))
            elif line.startswith(RU_RULE):
                parts = line[len(RU_RULE):].split("\t")
                if len(parts) == 4:
                    rules.append(parts)
    return Russian(entries, rules)


def build(dic: Path = DIC, aff_path: Path = AFF, out: Path | None = None, today: str | None = None,
          ru_dic: Path = RU_DIC, ru_aff: Path = RU_AFF) -> tuple[Path, int]:
    """Expand and filter the dictionary and write the local file (mode 644). Returns its path and word count."""
    out = Path(out) if out else local_path()
    if out is None:
        raise DeWordsError("the local list is turned off (%s is empty): give --out" % ENV)
    try:
        dic_text = dic.read_text(encoding="utf-8", errors="replace")
        aff_text = aff_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise DeWordsError("the dictionary is not on this host: sudo apt-get install -y hunspell-de-de") from None
    aff = parse_aff(aff_text)
    words, counts = build_words(dic_text, aff)
    talk = talk_words(dic_text, aff, words)
    today = today or _dt.date.today().isoformat()
    head = [MARKER, "# source: hunspell de_DE (igerman98), GPLv2/GPLv3", "# version: %s" % (aff.version or "unknown"),
            "# built: %s" % today, "# words: %d" % len(words),
            "# dropped: %d proper-name entries, %d forms by the leak guard" % (counts["proper"], counts["dropped"])]
    russian = russian_lines(ru_dic, ru_aff)
    if russian:
        head.append("# russian: %d entries of hunspell ru_RU (ru_RU.aff and .dic, its own licence)"
                    % sum(x.startswith(RU_STEM) for x in russian))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text("\n".join(head + sorted(words) + [TALK_MARK + w for w in sorted(talk)] + russian) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)
    return out, len(words)


# --------------------------------------------------------------------------- reading


def laptop_file() -> Path:
    """The list of a laptop of the owner: a copy of LOCAL_FILE of the host in the folder of `awb clean`, where no
    /etc/awb is (the measure on his Mac of 2026-12-14 lost words the host knows)."""
    return Path(os.environ.get("AWB_LAPTOP_HOME") or "~/awb-laptop").expanduser() / "de-words.txt"


def local_path() -> Path | None:
    """The path of the local list: AWB_DE_WORDS when set (empty: off), else LOCAL_FILE, on a laptop without one
    `laptop_file`."""
    env = os.environ.get(ENV)
    if env is None:
        own = laptop_file()
        return own if own.is_file() and not LOCAL_FILE.is_file() else LOCAL_FILE
    return Path(env) if env.strip() else None


def load(path: Path | None = None) -> frozenset[str]:
    """The words of the local list, case folded; a missing or unreadable file (or a file without the marker)
    gives an empty set: the wipe works as without it."""
    path = path if path is not None else local_path()
    if path is None:
        return frozenset()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return frozenset()
    if not text.startswith(MARKER):
        return frozenset()
    return frozenset(line.strip().casefold() for line in text.splitlines() if line.strip() and not line.startswith("#"))


def load_talk(path: Path | None = None) -> frozenset[str]:
    """The words of the lines with TALK_MARK; empty for a missing file and for one built before 2026-12-14."""
    path = path if path is not None else local_path()
    try:
        text = path.read_text(encoding="utf-8") if path is not None else ""
    except OSError:
        return frozenset()
    if not text.startswith(MARKER):
        return frozenset()
    n = len(TALK_MARK)
    return frozenset(line[n:].strip() for line in text.splitlines() if line.startswith(TALK_MARK))


def status(path: Path | None = None) -> dict:
    """{present, path, words, built, version} of the local list, from its header lines."""
    path = path if path is not None else local_path()
    out = {"present": False, "path": str(path) if path else "", "words": 0, "built": "", "version": ""}
    if path is None:
        return out
    try:
        with open(path, encoding="utf-8") as fh:
            head = [fh.readline() for _ in range(8)]
    except OSError:
        return out
    if not head or not head[0].startswith(MARKER):
        return out
    out["present"] = True
    for line in head:
        key, _, value = line[1:].strip().partition(":") if line.startswith("#") else ("", "", "")
        value = value.strip()
        if key == "words" and value.isdigit():
            out["words"] = int(value)
        elif key in ("built", "version"):
            out[key] = value
    return out


def status_line(path: Path | None = None) -> str:
    s = status(path)
    if not s["present"]:
        return ("German word list (local): absent, the hand list only and no search for a lone word no list knows "
                "(awb rules build-de-words as root)")
    return "German word list (local): %d words, built %s from hunspell de_DE %s" % (s["words"], s["built"], s["version"])


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb rules", description="Local rules files of this host, never committed.")
    sub = ap.add_subparsers(dest="command")
    b = sub.add_parser("build-de-words", help="the German word list of the wipe from the hunspell de_DE dictionary "
                                              "(root: it writes %s)" % LOCAL_FILE)
    b.add_argument("--dic", type=Path, default=DIC)
    b.add_argument("--aff", type=Path, default=AFF)
    b.add_argument("--out", type=Path, default=None, help="another path (default %s or %s)" % (LOCAL_FILE, ENV))
    sub.add_parser("status", help="whether the local German list is present, its word count and build date")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command == "build-de-words":
        try:
            path, n = build(args.dic, args.aff, args.out)
        except DeWordsError as err:
            print("awb rules: %s" % err, file=sys.stderr)
            return 1
        except PermissionError:
            print("awb rules: %s is not writable: run it as root (sudo awb rules build-de-words)"
                  % (args.out or local_path()), file=sys.stderr)
            return 1
        print("awb rules: %d German words written to %s" % (n, path))
        return 0
    if args.command == "status":
        print(status_line())
        return 0
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
