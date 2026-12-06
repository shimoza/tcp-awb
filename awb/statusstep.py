"""Whose step a status line is and the command of that step (item 6 of the UX review of 2026-11-28).

Some lines of the board and of `awb owner status` named a state and no step: a failed weekly refresh, the entries of
a recheck that are for the owner, documentation hosts added on the host, a wipe that was never measured, deliverables
without a review record, a red check, imports with failed files. `of(line)` reads such a line and returns its steps as (who, what): who is one
of WHO, what is the command the code that writes the line names; for a red check `awb build wait C-NNN`, which prints
the state of the check and the path of its result (the step itself carries ids only, never a path of the host). A
line it does not know has no step. `his(steps)` says whether one of them is the owner's: a line with steps and none of
his leaves his list and stays on the dev view.
"""
from __future__ import annotations

import re

from awb import codes

DEVELOPMENT, DESK, PROJECT, OWNER = "development", "desk", "project session", "your terminal"
WHO = (DEVELOPMENT, DESK, PROJECT, OWNER)
REFRESH_UNIT = "awb-refresh-weekly.service"
_REFRESH = re.compile(r"^refresh: weekly run failed: (?:([a-z][a-z-]{1,30}): )?")
_RECHECK = re.compile(r"^recheck: .*?\b([0-9]{1,5}) for the owner\b")
_HOSTS = re.compile(r"^[0-9]+ hosts? added on the host, not in the repository$")
_WIPE = re.compile(r"^wipe: not measured yet$")
_DELIVERABLES = re.compile(r"^(?:- )?Deliverables: .*\b[0-9]+ (?:missing|unreadable)\b")
_HOST = re.compile(r"^host: ")
_HOST_UNIT = re.compile(r"\b(awb-[a-z0-9-]{1,60}(?:\.timer)?) \((?:[a-z-]{1,20}) since ")
_HOST_SEAL = re.compile(r"\bonly the full seal repairs: ")
_HOST_DEPLOY = re.compile(r"\bthe next deploy repairs: ")
_HOST_ACCESS = re.compile(r"\bone side wrote and the other cannot read: ")
_RED_CHECK = re.compile(r"\bcheck (C-[0-9]{3,4}) red\b")
_IMPORTS = re.compile(r"^imports: [0-9]+ file\(s\) failed, originals in the vault: ")
_IMPORTS_HELD = re.compile(r"^imports held: [0-9]+ file\(s\) a redo does not bring ")
_IMPORT = re.compile(r"\b(%s) ([0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6})\b" % codes.TCP_PROJECT_WIDE)


def of(line: str) -> list[tuple[str, str]]:
    """The steps of one status line, [] for a line that names its step itself or has none."""
    line = (line or "").strip()
    m = _REFRESH.match(line)
    if m:
        return [(DEVELOPMENT, "awb refresh --part %s" % m.group(1) if m.group(1) else "awb refresh weekly"),
                (DEVELOPMENT, "journalctl -u %s -n 50" % REFRESH_UNIT)]
    m = _RECHECK.match(line)
    if m and int(m.group(1)):
        return [(DESK, "awb kb recheck-run --dry-run lists the %s entries, each with what it needs from you"
                 % m.group(1))]
    if _HOSTS.match(line):
        return [(DEVELOPMENT, "awb doc hosts lists them; they go into rules/allow-domains.txt with the next commit")]
    if _WIPE.match(line):
        return [(DEVELOPMENT, "awb refresh --part wipe")]
    if _HOST.match(line):
        steps = [(DEVELOPMENT, "journalctl -u %s -n 50" % unit) for unit in dict.fromkeys(_HOST_UNIT.findall(line))]
        if _HOST_DEPLOY.search(line):
            steps.append((DEVELOPMENT, "sudo awb deploy"))
        if _HOST_SEAL.search(line):
            steps.append((OWNER, "sudo seal/setup.sh in the repository, then sudo seal/verify.sh"))
        if _HOST_ACCESS.search(line):
            steps.append((DEVELOPMENT, "chgrp and chmod g+rX of the places named, as the owner; then the fix of what "
                                       "wrote them"))
        return steps or [(DEVELOPMENT, "sudo awb host watch")]
    if _DELIVERABLES.match(line):
        return [(PROJECT, "awb review status")]
    if _IMPORTS_HELD.match(line):
        # awb/importfail.py held_line: no reader, an empty file or the same failure after a redo; the reader first
        return [(DEVELOPMENT, "a reader or a fix of the check for the states named, then name the redo to the owner")]
    if _IMPORTS.match(line):
        # awb/importfail.py: once the cause is fixed, one command per import runs its failed files again
        return [(OWNER, "awb import %s --redo %s" % pair) for pair in dict.fromkeys(_IMPORT.findall(line))]
    # U-3 of the review of 2026-11-28: ids and a command only, never a path of the host (the board is codes only)
    return [(DEVELOPMENT, "awb build wait %s" % check) for check in dict.fromkeys(_RED_CHECK.findall(line))]


def his(steps: list[tuple[str, str]]) -> bool:
    return any(who == OWNER for who, _ in steps)


def lines(line: str, indent: str = "    ") -> list[str]:
    """The step lines to print under LINE: `    step (development): awb refresh --part wipe`."""
    return ["%sstep (%s): %s" % (indent, who, what) for who, what in of(line)]
