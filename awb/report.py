"""The two intake reports.

The public report goes to the shared side next to the sanitised outputs. It carries the date, the customer
code and, per file id, the kind, the state, the counts of replaced items per class and the notes of the
readers. It never carries an original file name, a matched value, a candidate or the map from a value to its
token. It says how many candidates were reviewed, why each code and token of the copies stands there (the section
Decisions: the code or token, its class, the reason and the count, never the value) and how many candidates the
checks kept as written, per reason (the section Kept as written).

The private report goes to the vault, file mode 600. It carries everything: original file names, member and
attachment names, reader metadata, every matched value with its token and positions, the candidates and every
dropped item with its reason. A working session never reads it.

This module only renders and writes. `awb.intake` decides what goes in.
"""
from __future__ import annotations

import os
import secrets
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

PUBLIC_NAME = "intake-report.md"
PATHS_SECTION = "## Paths"
"""The section of the private report with the relative path of each file of a folder import (awb import CODE DIR)."""
"""File name of the public report inside `<shared>/outbox/<CUST>/`."""

MAX_POSITIONS = 5
"""How many positions of one value per part the private report lists."""


@dataclass
class Part:
    """One extraction: the file itself (part id = file id) or a member or attachment (F-ABCD.1, F-ABCD.1.2)."""

    part_id: str
    label: str                      # original file name, member name or attachment name: private only
    kind: str
    state: str
    notes: list[str] = field(default_factory=list)          # as the reader wrote them: private
    public_notes: list[str] = field(default_factory=list)   # the same notes after sanitising: public
    meta: dict = field(default_factory=dict)                # reader metadata: private
    counts: Counter = field(default_factory=Counter)        # class -> items replaced in the output


@dataclass
class FileRecord:
    """One file given to the intake."""

    file_id: str
    original_name: str              # private only
    kind: str
    state: str
    relative_path: str = ""         # the path below the folder of `awb import CODE DIR`, as written: private only
    public_path: str = ""           # the same path after the wipe of the content, in the copy and the public report
    parts: list[Part] = field(default_factory=list)          # parts[0] is the file itself
    output: Path | None = None
    original: Path | None = None    # where the original went in the vault, None when it stayed
    reasons: list[str] = field(default_factory=list)         # dropped items and why: private
    check_classes: Counter = field(default_factory=Counter)  # class -> hits of the final check that withheld the copy
    headings: int = 0         # names the wipe took out of the headings of the copy (class heading of a dry run)
    tree: dict = field(default_factory=dict)         # part id -> path of a member in the archive tree: private only
    tree_public: dict = field(default_factory=dict)  # part id -> the same path wiped, its copy below <file id>/
    tree_state: dict = field(default_factory=dict)   # part id -> copied | withheld (the member copies of a package)
    base: object = None       # the put this file comes back from (awb/putbase.py Base, B-133): private only, never shown
    returned: dict = field(default_factory=dict)     # the return path: put key, date, lines kept, checked, every wipe
    picture: int = 0          # a PNG, JPEG or WEBP of its own: the pictures held of it (ask 2026-12-17-tcp-bqxi-4)

    def counts(self) -> Counter:
        total: Counter = Counter()
        for part in self.parts:
            total.update(part.counts)
        return total


@dataclass
class Hit:
    """One distinct value found by detection, with the token that stands for it. Private only."""

    token: str
    cls: str
    value: str
    where: dict = field(default_factory=dict)   # "F-ABCD.1 text" -> list of positions
    count: int = 0
    rule: str = ""            # the rule that found a wiped value (awb.wipe.RULE_LABELS, or "learned form")
    reason: str = ""          # why it was replaced, in words that carry no value (the Decisions of both reports)


@dataclass
class Run:
    """Everything one intake run knows, for both reports."""

    date: str
    time: str
    customer: str
    new_customer: bool
    files: list[FileRecord] = field(default_factory=list)
    hits: list[Hit] = field(default_factory=list)
    candidates: list[tuple[str, str]] = field(default_factory=list)   # (part id, candidate): private
    register_forms: int = 0
    stopped: bool = False     # the stop of --review: candidates listed, nothing written
    reviewed: int = 0         # candidates handed to the review before this run
    learned: list[tuple[str, str, str]] = field(default_factory=list)   # (form, class, from value): private
    spared: Counter = field(default_factory=Counter)   # (reason, rule in words) -> candidates kept as written
    numbers_kept: int = 0     # phone-shaped numbers kept as written after the label of another kind of number
    learn: Counter = field(default_factory=Counter)   # the learning loop of the wipe: learned, waiting, refused
    trusted: bool = False     # awb import --trusted: the trusted fast path, no name guessed (awb/intake/fastpath.py)


TRUSTED_HEAD = "trusted fast path: no names guessed"
"""The line of the head of both reports of a trusted run."""


# --------------------------------------------------------------------------- helpers


def _cell(value) -> str:
    """A value made safe for one Markdown table cell."""
    text = str(value)
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


CLASS_WORDS = {"person": "person", "owner": "owner", "company": "company", "place": "place", "unknown": "name",
               "name": "registered"}
"""The word of a class in a line for the reader, the same in the import summary and in the reports: the classes of
wipe mode by the word of their token ([person 1], [owner], [name 2]) and a registered form (it becomes a code) as
registered."""


def counts_text(counts: Counter, raw: bool = False) -> str:
    """The counts per class in one line. `raw` keeps the class names as the check gives them (a message of the final
    check: name 1 is a registered form left in a text)."""
    order = {cls: i for i, cls in enumerate(CLASS_WORDS)}
    items = sorted(((cls, n) for cls, n in counts.items() if n), key=lambda kv: (order.get(kv[0], len(order)), kv[0]))
    word = (lambda cls: cls) if raw else (lambda cls: CLASS_WORDS.get(cls, cls))
    return ", ".join("%s %d" % (word(cls), n) for cls, n in items) if items else "none"


def _notes_text(notes: list[str]) -> str:
    return "; ".join(n for n in notes if n) or "none"


TOKEN_CLASSES = (("person", "person"), ("owner", "owner"), ("company", "company"), ("place", "place"),
                 ("unknown", "name"))
"""The classes of wipe mode and the word of their token ([person 1], [owner], [name 2])."""


def wiped_by_rule(run: Run) -> list[tuple[str, list[tuple[str, int]]]]:
    """(token word, [(rule, replacements)]) for every token class of the run, the rules most frequent first."""
    out = []
    for cls, word in TOKEN_CLASSES:
        counts: Counter = Counter()
        for h in run.hits:
            if h.rule and h.cls == cls:
                counts[h.rule] += h.count
        if counts:
            out.append((word, sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))))
    return out


MAX_DECISIONS = 400
"""How many rows the Decisions section of the public report lists; the private report lists every value."""
NUMBER_LABEL = "number-label"
"""The reason of a phone-shaped number kept as written (patterns._labelled_number), next to those of awb.wipe."""


def decisions(run: Run) -> list[tuple[str, str, str, int, str]]:
    """(token or code, class word, reason, replacements, file ids) of every replaced thing of the run, ordered by
    class and token. No value: a row names the code or token that stands in the copies."""
    order = {cls: i for i, cls in enumerate(CLASS_WORDS)}
    rows = []
    for h in run.hits:
        if not h.token or not h.count:
            continue
        ids = sorted({where.split()[0] for where in h.where})
        shown = ", ".join(ids[:3]) + (" and %d more" % (len(ids) - 3) if len(ids) > 3 else "")
        rows.append((order.get(h.cls, len(order)), h.token, CLASS_WORDS.get(h.cls, h.cls),
                     h.reason or h.rule or "pattern", h.count, shown))
    merged: dict[tuple, list] = {}
    for rank, token, word, reason, count, shown in rows:
        row = merged.setdefault((rank, token, word, reason), [0, shown])
        row[0] += count
    return [(token, word, reason, v[0], v[1]) for (rank, token, word, reason), v in sorted(merged.items())]


def kept_rows(run: Run) -> list[tuple[str, str, int]]:
    """(reason, rule in words, candidates) the checks kept as written, the most frequent first."""
    rows = [(reason, rule, n) for (reason, rule), n in run.spared.items() if n]
    if run.numbers_kept:
        rows.append((NUMBER_LABEL, "phone pattern", run.numbers_kept))
    return sorted(rows, key=lambda r: (-r[2], r[0], r[1]))


def _decision_lines(run: Run, limit: int | None) -> list[str]:
    rows = decisions(run)
    lines = []
    if rows:
        lines += ["## Decisions", "",
                  "Why each code and token of the copies stands there: the rule or the pattern that replaced the "
                  "value, never the value. A token that is a term goes to the keep list (awb register keep).", "",
                  "| code or token | class | reason | count | files |", "| --- | --- | --- | --- | --- |"]
        lines += ["| %s | %s | %s | %d | %s |" % (_cell(t), _cell(w), _cell(r), n, _cell(f))
                  for t, w, r, n, f in (rows if limit is None else rows[:limit])]
        if limit is not None and len(rows) > limit:
            lines.append("")
            lines.append("And %d more rows, see the private report." % (len(rows) - limit))
        lines.append("")
    kept = kept_rows(run)
    if kept:
        lines += ["## Kept as written", "",
                  "Candidates a rule found and a check kept as written, counted once per value and rule: a German "
                  "compound noun, a technical word, a plain word, a phrase of the keep list, a number after the label "
                  "of another kind of number.", "",
                  "| reason | rule | candidates |", "| --- | --- | --- |"]
        lines += ["| %s | %s | %d |" % (_cell(reason), _cell(rule), n) for reason, rule, n in kept]
        lines.append("")
    return lines


# --------------------------------------------------------------------------- public report


def extractor_word(run: Run) -> str | None:
    """`unit` when any pdf of the run was read in a unit, else `direct` when one was read, else None."""
    words = {part.meta.get("extractor") for f in run.files for part in f.parts}
    return "unit" if "unit" in words else "direct" if "direct" in words else None


def customer_text(customer: str) -> str:
    """The customer line of a report: the code, or none and the project for a project without a customer."""
    return "none (project %s)" % customer if customer.startswith(("tcp-", "hcs-")) else customer


def render_public(run: Run) -> str:
    """The public report: codes, kinds, states, counts and notes. No name, no value, no candidate."""
    states = Counter(f.state for f in run.files)
    total: Counter = Counter()
    for f in run.files:
        total.update(f.counts())
    outputs = sum(1 for f in run.files if f.output is not None)
    lines = [
        "# Intake report %s" % run.customer,
        "",
        "- date: %s" % run.date,
        "- customer: %s" % customer_text(run.customer),
        "- files: %d" % len(run.files),
        "- outputs: %d" % outputs,
        "- states: %s" % (", ".join("%s %d" % kv for kv in sorted(states.items())) or "none"),
        *(["- extractor: %s" % word] if (word := extractor_word(run)) else []),
        *(["- mode: %s" % TRUSTED_HEAD] if run.trusted else []),
        "",
        "| file id | kind | state | replaced | notes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for f in run.files:
        for part in f.parts:
            state = f.state if part.part_id == f.file_id else part.state
            lines.append("| %s | %s | %s | %s | %s |" % (
                part.part_id, _cell(part.kind), _cell(state), _cell(counts_text(part.counts)),
                _cell(_notes_text(part.public_notes)),
            ))
    lines += [
        "",
        "Totals: %s replaced over %d files." % (counts_text(total), len(run.files)),
        "",
    ]
    failed = [f for f in run.files if f.state == "failed"]
    if failed:
        lines += ["Failed, no output: %s." % ", ".join(f.file_id for f in failed), ""]
        stayed = [f.file_id for f in failed if f.original is None]
        moved = [f.file_id for f in failed if f.original is not None]
        if stayed:
            lines += ["Originals still in the inbox: %s." % ", ".join(stayed), ""]
        if moved:
            lines += ["Originals moved to the vault although no output was written: %s." % ", ".join(moved), ""]
    unread = [f.file_id for f in run.files if f.state in ("unreadable", "unsupported")]
    if unread:
        lines += ["Not read as text, review the original in the vault: %s." % ", ".join(unread), ""]
    # a PNG, JPEG or WEBP of its own (his screenshots, ask 2026-12-17-tcp-bqxi-4): held as a picture, one release
    shots = [f.file_id for f in run.files if f.picture and f.output is None]
    if shots:
        lines += ["Pictures of their own, held on the vault side (nothing reads text out of a picture, the owner's look "
                  "is its name check): %s. Look and release on the owner console (Projects, Pictures) or after the look: awb images release %s %s --all puts them into "
                  "input/FILEID-img/ of the project." % (", ".join(shots), run.customer, " ".join(shots)), ""]
    # a font or an empty file holds no text by its nature: final, nothing to review and nothing to redo
    blank = [f.file_id for f in run.files if f.state == "no text"]
    if blank:
        lines += ["No text to read (a font or an empty file), no copy needed: %s." % ", ".join(blank), ""]
    paths = [f for f in run.files if f.public_path]
    if paths:
        lines += ["## Paths", "", "The path of each file below the folder of the import, wiped like its content.", "",
                  "| file id | path |", "| --- | --- |"]
        lines += ["| %s | %s |" % (f.file_id, _cell(f.public_path)) for f in paths]
        lines.append("")
    lines += returned_lines(run)
    rules = wiped_by_rule(run)
    if rules:
        lines += ["## Wiped", "",
                  "Every name the candidate rules recognised is a token of its class, numbered in this run. A "
                  "[name] that a rule of capitalised words found may be a term: say so in one line.", "",
                  "| token | rules that fired |", "| --- | --- |"]
        lines += ["| [%s] | %s |" % (word, _cell(", ".join("%s %d" % kv for kv in counts)))
                  for word, counts in rules]
        lines.append("")
    lines += _decision_lines(run, MAX_DECISIONS)
    lines += learn_lines(run)
    return "\n".join(lines)


RETURNED_SECTION = "## Returned files"


def returned_lines(run: Run) -> list[str]:
    """The files that came back from a put of the project (the return path, awb/putbase.py, B-133): which put, how
    many lines passed as the project wrote them, how many lines of the owner were checked, and every line the wipe
    changed with its place against the put, so that nothing of a review round is lost without a word."""
    back = [f for f in run.files if f.returned]
    if not back:
        return []
    lines = [RETURNED_SECTION, "",
             "A file that matches a copy the project put: only the lines the owner changed or added were checked, every "
             "other line is the project's own and stays as written. No head is added to the copy.", "",
             "| file id | put | date | lines as written | owner lines checked | lines wiped |",
             "| --- | --- | --- | --- | --- | --- |"]
    for f in back:
        r = f.returned
        lines.append("| %s | %s | %s | %d | %d | %d |" % (
            f.file_id, _cell(r.get("key") or "-") + (" (same bytes)" if r.get("same") else ""),
            _cell(r.get("date") or "-"), int(r.get("kept", 0)), int(r.get("checked", 0)), len(r.get("wipes") or ())))
    wipes = [(f.file_id, w) for f in back for w in f.returned.get("wipes") or ()]
    if wipes:
        lines += ["", "| file id | line | against the put | replaced |", "| --- | --- | --- | --- |"]
        lines += ["| %s | %d | %s | %s |" % (fid, w["line"], _cell(w["against"]), _cell(w["replaced"]))
                  for fid, w in wipes]
    lines.append("")
    return lines


LEARN_SECTION = "## Learned exceptions"
LEARN_WORDS = (("learned", "learned"), ("waiting", "waiting for review"), ("refused", "refused"))


def learn_lines(run: Run) -> list[str]:
    """The counts of the learning loop of the wipe (awb/wipelearn.py) for an import that ran it: the tokenised
    words it learned (they pass the calibration pack and are kept from the next import on), the ones that wait for
    the review and the ones the pack refused. Counts only."""
    if not run.learn:
        return []
    return [LEARN_SECTION, "", "| outcome | words |", "| --- | --- |",
            *["| %s | %d |" % (word, int(run.learn.get(key, 0))) for key, word in LEARN_WORDS], ""]


def render_minimal(run: Run) -> str:
    """The public report without the table and without notes: date, customer code and counts only. Used when
    the full report does not pass the final check."""
    states = Counter(f.state for f in run.files)
    return "\n".join([
        "# Intake report %s" % run.customer,
        "",
        "- date: %s" % run.date,
        "- customer: %s" % customer_text(run.customer),
        "- files: %d" % len(run.files),
        "- outputs: %d" % sum(1 for f in run.files if f.output is not None),
        "- states: %s" % (", ".join("%s %d" % kv for kv in sorted(states.items())) or "none"),
        *(["- extractor: %s" % word] if (word := extractor_word(run)) else []),
        *(["- mode: %s" % TRUSTED_HEAD] if run.trusted else []),
        "",
        "The detailed report was withheld because it did not pass the final check, see the private report.",
        "",
    ])


# --------------------------------------------------------------------------- private report


def _where(h: Hit) -> str:
    return "; ".join(
        "%s at %s" % (k, ", ".join(str(p) for p in v[:MAX_POSITIONS]) + (" ..." if len(v) > MAX_POSITIONS else ""))
        for k, v in h.where.items())


def render_private(run: Run) -> str:
    """The private report: everything, including original names, values, tokens, positions, candidates."""
    lines = [
        "# Private intake report %s" % run.customer,
        "",
        "Vault side only. This file holds original names and matched values.",
        "",
        "- date: %s %s" % (run.date, run.time),
        "- customer: %s%s" % (customer_text(run.customer),
                              " (new code issued by this run)" if run.new_customer else ""),
        "- mode: %s" % ("stopped for the review" if run.stopped else TRUSTED_HEAD if run.trusted else "wipe"),
        "- register forms used: %d" % run.register_forms,
        "- candidates: %d" % len(run.candidates),
        "- reviewed before this run: %d" % run.reviewed,
        "",
    ]
    if run.stopped:
        lines += [
            "Stopped for the review (--review): the candidates below look like names that are not in the register. "
            "Nothing was written to the outbox and no original was moved. The review registers the marked names "
            "and keeps the rest; the run then goes on in wipe mode, where a candidate left for later becomes a "
            "token.",
            "",
        ]

    lines += ["## Files", "", "| file id | original name | kind | state | output | original in the vault |",
              "| --- | --- | --- | --- | --- | --- |"]
    for f in run.files:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            f.file_id, _cell(f.original_name), _cell(f.kind), _cell(f.state),
            _cell(f.output.name if f.output else "none"), _cell(f.original if f.original else "not moved"),
        ))
    lines.append("")

    if any(f.relative_path for f in run.files):
        # read back by awb import --redo (importcmd.last_paths): the path of the copy stays the same
        lines += [PATHS_SECTION, "", "| file id | relative path | path in the copy |", "| --- | --- | --- |"]
        lines += ["| %s | %s | %s |" % (f.file_id, _cell(f.relative_path), _cell(f.public_path or "none"))
                  for f in run.files if f.relative_path]
        lines.append("")

    lines += ["## Parts", "", "| part id | name | kind | state | replaced | notes |",
              "| --- | --- | --- | --- | --- | --- |"]
    for f in run.files:
        for part in f.parts:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                part.part_id, _cell(part.label), _cell(part.kind), _cell(part.state),
                _cell(counts_text(part.counts)), _cell(_notes_text(part.notes)),
            ))
    lines.append("")

    meta_rows = []
    for f in run.files:
        for part in f.parts:
            for key, value in sorted(part.meta.items(), key=lambda kv: str(kv[0])):
                meta_rows.append("| %s | %s | %s |" % (part.part_id, _cell(key), _cell(value)))
    lines += ["## Metadata", ""]
    if meta_rows:
        lines += ["| part id | key | value |", "| --- | --- | --- |"] + meta_rows
    else:
        lines.append("none")
    lines.append("")

    lines += ["## Replacements", "",
              "Positions are character offsets. For \"detect\" and \"file name\" they point into the text the reader "
              "gave for detection (detect text, output text and metadata joined) and for \"raw parts\" into the raw "
              "part text; for \"output\" and \"note\" into the text of that sanitising pass. They are not offsets "
              "into the original file.", "",
              "| token | class | value | count | where and positions |",
              "| --- | --- | --- | --- | --- |"]
    for h in sorted((h for h in run.hits if not h.rule), key=lambda h: (h.token, h.value.casefold())):
        lines.append("| %s | %s | %s | %d | %s |" % (h.token, h.cls, _cell(h.value), h.count, _cell(_where(h))))
    lines.append("")

    lines += ["## Wiped", "",
              "Every value the candidate rules recognised as a name, with its class, its token, the rule that found it "
              "and where. A term wiped by mistake goes to the keep list (awb register keep), then awb import --redo.",
              ""]
    wiped = sorted((h for h in run.hits if h.rule), key=lambda h: (h.cls, h.token, h.value.casefold()))
    if wiped:
        lines += ["| value | class | token | rule | count | where and positions |",
                  "| --- | --- | --- | --- | --- | --- |"]
        lines += ["| %s | %s | %s | %s | %d | %s |" % (_cell(h.value), h.cls, h.token, _cell(h.rule), h.count,
                                                      _cell(_where(h))) for h in wiped]
    else:
        lines.append("none")
    lines.append("")

    lines += ["## Learned forms", ""]
    if run.learned:
        lines += ["| form | class | from |", "| --- | --- | --- |"]
        lines += ["| %s | %s | %s |" % (_cell(form), cls, _cell(src)) for form, cls, src in run.learned]
    else:
        lines.append("none")
    lines.append("")

    if run.stopped:
        lines += ["## Candidates", ""]
        if run.candidates:
            lines += ["| part id | candidate |", "| --- | --- |"]
            lines += ["| %s | %s |" % (pid, _cell(c)) for pid, c in run.candidates]
        else:
            lines.append("none")
        lines.append("")

    lines += ["## Dropped items and reasons", ""]
    reasons = [(f.file_id, r) for f in run.files for r in f.reasons]
    if reasons:
        lines += ["- %s: %s" % (fid, r) for fid, r in reasons]
    else:
        lines.append("none")
    lines.append("")
    kept = kept_rows(run)
    if kept:
        lines += ["## Kept as written", "",
                  "Candidates a rule found and a check kept as written, counted once per value and rule.", "",
                  "| reason | rule | candidates |", "| --- | --- | --- |"]
        lines += ["| %s | %s | %d |" % (_cell(reason), _cell(rule), n) for reason, rule, n in kept]
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- writing


def _mkdir(path: Path, mode: int) -> None:
    """A folder open to the group (750) is one of the shared side, where the group-shared tree of a sealed host
    keeps its modes (config.make_dir); a private folder (700) of the vault side gets exactly its mode."""
    from awb import config

    config.make_dir(path, mode, shared=bool(mode & 0o070))


def write_new(path: Path, text: str, mode: int, dir_mode: int) -> Path:
    """Write `text` to a new file with `mode`. When the name is taken, -2, -3 ... is added before the suffix."""
    path = Path(path)
    _mkdir(path.parent, dir_mode)
    candidate = path
    n = 1
    while True:
        try:
            fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
            break
        except FileExistsError:
            n += 1
            candidate = path.with_name("%s-%d%s" % (path.stem, n, path.suffix))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(candidate, mode)
    return candidate


def write_replace(path: Path, text: str, mode: int, dir_mode: int) -> Path:
    """Write `text` to `path`, replacing an older file atomically."""
    path = Path(path)
    _mkdir(path.parent, dir_mode)
    # a new name every time, opened exclusively and never through a link: on the shared side the work user
    # could plant a link under the old fixed name (the review of 2026-09-27)
    tmp = path.with_name(".%s.%s.tmp" % (path.name, secrets.token_hex(6)))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
        os.fchmod(fh.fileno(), mode)
    os.replace(tmp, path)
    return path


def write_private(path: Path, run: Run) -> Path:
    """Write the private report, file mode 600 and folder mode 700. Returns the path actually written."""
    return write_new(path, render_private(run), 0o600, 0o700)


def write_public(path: Path, text: str) -> Path:
    """Write the public report text, file mode 640 and folder mode 750."""
    return write_replace(path, text, 0o640, 0o750)
