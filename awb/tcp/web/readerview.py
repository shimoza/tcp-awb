"""What a reader of the portal does not see of the project files: the items that wait on the owner and the owner's
decisions (2026-12-23). The read API of the projects cuts them out of STATE.md, OPEN.md and SCOPE.md before it counts
or lists anything, so the board, the project page and the context of the project chat agree.

- a section whose ## heading names the owner goes as a whole, in every file;
- a dash item of OPEN.md that names the owner goes, open or settled (the rule of the owner's own list,
  `projects._owner_items`, without its exception for settled items: a settled one is a decision);
- a dash item under "## Waiting on" of STATE.md that names the owner goes;
- in every file an item or paragraph that starts with "Owner:" or carries "owner's word" goes.

An item goes with its continuation lines. The Status: and Next: lines of STATE.md are the status of the project and
stay as written.
"""
from __future__ import annotations

import re

_NAMED = re.compile(r"\bowner\b", re.IGNORECASE)
_DECISION = re.compile(r"\bowner['\u2019]s word\b|^\s*(?:- )?(?:\[[ x]\]\s*)?(?:[0-9]{4}-[0-9]{2}-[0-9]{2}\s+)?owner:",
                       re.IGNORECASE)
_STATUS = re.compile(r"^(?:Status|Next):")


def _blocks(text: str):
    """The text as blocks of lines: a heading, a blank line, a status line, a dash item with what belongs to it or a
    paragraph. Joined again they are the text."""
    block: list[str] = []
    item, fence = False, ""
    for line in text.splitlines(keepends=True):
        marker = re.match(r"\s*(`{3,}|~{3,})", line)
        if fence:                                       # a "# comment" inside a fenced block is no heading
            block.append(line)
            if marker and marker[1].startswith(fence):
                fence = ""
            continue
        if marker:
            fence = marker[1]
            block.append(line)
            continue
        blank, indented = not line.strip(), line[:1] in (" ", "\t")
        if block and indented and not blank:
            block.append(line)                          # a continuation, also after a blank line inside an item
            continue
        if block and blank and item:
            block.append(line)
            continue
        if block and not blank and not line.startswith(("- ", "#")) and not _STATUS.match(line) \
                and block[-1].strip() and not block[0].startswith("#") and not _STATUS.match(block[0]):
            block.append(line)
            continue
        if block:
            yield "".join(block)
        block, item = [line], line.startswith("- ")
    if block:
        yield "".join(block)


def text_of(name: str, text: str) -> str:
    """The text of the project file `name` as a reader gets it."""
    out: list[str] = []
    owner_section = waiting = False
    for block in _blocks(text):
        if block.startswith(("# ", "## ")):
            heading = block.splitlines()[0]
            owner_section = heading.startswith("## ") and bool(_NAMED.search(heading))
            waiting = heading[3:].strip().lower() == "waiting on"
        if owner_section:
            continue
        if not _STATUS.match(block):
            if _DECISION.search(block):
                continue
            if block.startswith("- ") and (name == "OPEN.md" or (name == "STATE.md" and waiting)) \
                    and _NAMED.search(block):
                continue
        out.append(block)
    return "".join(out)


def steps_of(steps: list[dict]) -> list[dict]:
    """The steps of the board without the ones for the owner's terminal."""
    from awb import statusstep

    return [s for s in steps if s.get("who") != statusstep.OWNER]
