"""Compare two import runs of one project by their public reports: `awb compare REPORT_A REPORT_B`.

It reads the sections Wiped (per token class the rules that fired, with counts) and Kept as written (per reason and
rule the candidates a check kept) of two `intake-report.md` files and prints, per rule, the tokens made and the
candidates kept as written in A and in B and the change. Rule names, token classes and counts only: the public
report carries no value and nothing here prints one. Used to show that a redo (`awb import CODE --redo`) wiped
fewer harmless words. A second table shows the counts of the learning loop of the wipe (section Learned
exceptions: learned, waiting for review, refused) when either report has them.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

_SPLIT = re.compile(r"(?<!\\)\|")
_COUNT = re.compile(r"^(?P<rule>.+?)\s+(?P<n>\d+)$")


def _rows(text: str, heading: str) -> list[list[str]]:
    """The body rows of the first table under `## heading`, cells unescaped."""
    out: list[list[str]] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip() == heading
            continue
        if not inside or not line.startswith("|"):
            continue
        cells = [c.strip().replace("\\|", "|").replace("\\\\", "\\") for c in _SPLIT.split(line.strip())[1:-1]]
        if not cells or set(cells[0]) <= {"-", " "}:
            continue
        out.append(cells)
    return out[1:] if out else out   # the first row is the header


def read(text: str) -> tuple[Counter, Counter]:
    """(tokens per rule, kept per rule) of a public report."""
    tokens: Counter = Counter()
    for cells in _rows(text, "Wiped"):
        if len(cells) < 2:
            continue
        for part in cells[1].split(","):
            m = _COUNT.match(part.strip())
            if m:
                tokens[m.group("rule")] += int(m.group("n"))
    kept: Counter = Counter()
    for cells in _rows(text, "Kept as written"):
        if len(cells) >= 3 and cells[2].isdigit():
            kept[cells[1]] += int(cells[2])
    return tokens, kept


def learn_counts(text: str) -> Counter:
    """learned, waiting, refused of the section Learned exceptions (awb/wipelearn.py); empty without it."""
    words = {"learned": "learned", "waiting for review": "waiting", "refused": "refused"}
    out: Counter = Counter()
    for cells in _rows(text, "Learned exceptions"):
        if len(cells) >= 2 and cells[0] in words and cells[1].isdigit():
            out[words[cells[0]]] += int(cells[1])
    return out


def render_learn(a: str, b: str) -> str:
    """The counts of the learning loop in A and B, one table; empty when neither report has the section."""
    la, lb = learn_counts(a), learn_counts(b)
    if not la and not lb:
        return ""
    lines = ["| learning | A | B | change |", "| --- | --- | --- | --- |"]
    for k in ("learned", "waiting", "refused"):
        lines.append("| %s | %d | %d | %+d |" % (k, la[k], lb[k], lb[k] - la[k]))
    return "\n".join(lines)


def compare(a: str, b: str) -> list[tuple[str, int, int, int, int]]:
    """(rule, tokens A, tokens B, kept A, kept B) per rule, the rules of both reports, sorted by name."""
    ta, ka = read(a)
    tb, kb = read(b)
    rules = sorted(set(ta) | set(tb) | set(ka) | set(kb))
    return [(r, ta[r], tb[r], ka[r], kb[r]) for r in rules]


def render(rows: list[tuple[str, int, int, int, int]]) -> str:
    lines = ["| rule | tokens A | tokens B | change | kept A | kept B | change |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r, ta, tb, ka, kb in rows:
        lines.append("| %s | %d | %d | %+d | %d | %d | %+d |" % (r, ta, tb, tb - ta, ka, kb, kb - ka))
    t = [sum(x[i] for x in rows) for i in range(1, 5)]
    lines.append("| total | %d | %d | %+d | %d | %d | %+d |" % (t[0], t[1], t[1] - t[0], t[2], t[3], t[3] - t[2]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb compare", description="Compare two import runs by their public reports (counts only).")
    ap.add_argument("report_a", type=Path, help="intake-report.md of the earlier run")
    ap.add_argument("report_b", type=Path, help="intake-report.md of the later run (the redo)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    try:
        a = args.report_a.read_text(encoding="utf-8")
        b = args.report_b.read_text(encoding="utf-8")
    except OSError:
        print("awb compare: a report cannot be read", file=sys.stderr)
        return 1
    print(render(compare(a, b)))
    learn = render_learn(a, b)
    if learn:
        print()
        print(learn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
