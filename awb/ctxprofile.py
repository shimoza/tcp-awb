"""What a session loads at its start, by source (the context profile, 2026-12-06).

    awb context profile [--kind project|side|runner] [--json]
    awb context lean [status|week|on|off]     lean mode for a small subscription (awb/contextlean.py)

Three kinds of session:

- project: a project session of the work user in its project folder. The work rules (the seal copies
  seal/work-claude/CLAUDE.md to the work user's ~/.claude/CLAUDE.md byte for byte), the project's CLAUDE.md as the
  template writes it, the skill listing of the work user (skills/drafting), the SessionStart answer and the first
  UserPromptSubmit answer of `awb hook` (each at most hooks.INLINE_LIMIT bytes inline).
- side: a side session of the steering session in the repository (the owner). The owner's ~/.claude/CLAUDE.md,
  the repository's CLAUDE.md and CLAUDE.local.md, the MEMORY.md index of the client's auto memory (its first
  MEMORY_LINES lines), the skill and agent listing of the owner's skills and enabled plugins, the hook answers.
- runner: a task of the build runner. Its home CLAUDE.md (the seal copies the repository's CLAUDE.md into the home
  template; the client runs with --setting-sources user, so the clone's own CLAUDE.md is not loaded again) and the
  fixed header of build.HEADER in its first prompt. No skill, no memory, no hook that adds context.

Every row is measured from the files of this checkout where the seal copies them from the repository, so a cut in
a branch shows in its numbers before a deploy. The owner's own files (his ~/.claude/CLAUDE.md, the memory index,
the plugins of his account) are read where they are. Tokens are estimated as bytes / 4. A row marked "if" loads
only under a condition (named in its note) and is not in the total. The client's own system prompt and tool
definitions are not counted: the Workbench cannot change them. The method and the numbers are in
docs/context-profile.md. Reads file sizes and skill front matter only; prints sizes and paths, never content.
"""
from __future__ import annotations

import json
import math
import os
import pwd
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KINDS = ("project", "side", "runner")
MEMORY_LINES = 200
"""The client loads the first 200 lines of MEMORY.md into a session."""
EXAMPLE_CODE = "tcp-q7m4"
EXAMPLE_CUSTOMER = "CUST-Q7M4"
"""The codes of the example project the template is written for (the codes CLAUDE.md names as examples)."""


@dataclass
class Row:
    source: str
    size: int
    where: str = ""
    always: bool = True
    note: str = ""

    @property
    def tokens(self) -> int:
        return tokens(self.size)


@dataclass
class Profile:
    kind: str
    rows: list[Row] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(r.size for r in self.rows if r.always)

    @property
    def tokens(self) -> int:
        return sum(r.tokens for r in self.rows if r.always)


def tokens(size: int) -> int:
    return math.ceil(size / 4)


def _size(path: Path, lines: int | None = None) -> int | None:
    """The size in bytes of a regular file (its first `lines` lines when given), None when it cannot be read."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if lines is not None:
        data = b"".join(data.splitlines(keepends=True)[:lines])
    return len(data)


def _home(user: str | None) -> Path:
    if user:
        try:
            return Path(pwd.getpwnam(user).pw_dir)
        except KeyError:
            pass
    return Path.home()


def _tilde(path: Path, home: Path) -> str:
    """A path as a session would name it: under a home folder as ~/..., under the repository relative to it."""
    for base, prefix in ((REPO, ""), (home, "~/")):
        try:
            return prefix + path.relative_to(base).as_posix()
        except ValueError:
            continue
    return str(path)


_FRONT_RE = re.compile(r"\A---\n(.*?)\n---", re.S)


def front(path: Path) -> dict[str, str]:
    """The `name:` and `description:` of a skill's or an agent's front matter (folded lines joined)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    m = _FRONT_RE.match(text)
    if not m:
        return {}
    out: dict[str, str] = {}
    key = None
    for line in m.group(1).split("\n"):
        k = re.match(r"([A-Za-z_-]+):\s?(.*)$", line)
        if k and not line.startswith((" ", "\t")):
            key = k.group(1)
            out[key] = k.group(2).strip()
        elif key:
            out[key] = (out[key] + " " + line.strip()).strip()
    for k, v in out.items():
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            out[k] = v[1:-1]
    return out


def listing_size(folder: Path, prefix: str = "", kind: str = "skill") -> tuple[int, int]:
    """(bytes, entries) of the listing lines the client shows for the skills (or agents) under `folder`: one line
    "- PREFIXNAME: DESCRIPTION" per entry."""
    total = count = 0
    if kind == "skill":
        files = sorted(folder.glob("*/SKILL.md")) if folder.is_dir() else []
    else:
        files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    for f in files:
        fm = front(f)
        name = fm.get("name") or (f.parent.name if kind == "skill" else f.stem)
        line = "- %s%s: %s\n" % (prefix, name, fm.get("description", ""))
        total += len(line.encode("utf-8"))
        count += 1
    return total, count


# --------------------------------------------------------------------------- the three kinds

def _hook_rows(owner: bool) -> list[Row]:
    from awb import hooks

    cap = hooks.INLINE_LIMIT
    if owner:
        from awb import receipt

        line = len((receipt.RECEIPT_LINE % (5, 5, "0000000")).encode("utf-8")) + 1
        return [
            Row("hook SessionStart (receipt line, managed settings)", line, "awb hook session-start"),
            Row("hook SessionStart again (the awb plugin's hooks.json)", line, "plugin/hooks/hooks.json",
                note="the plugin names `awb hook`, the managed settings `/usr/local/bin/awb hook`: the client "
                     "runs both"),
            Row("hook UserPromptSubmit (dev, desk and hand-over notes)", cap, "awb hook prompt", always=False,
                note="if a note is waiting; at most %d bytes" % cap),
        ]
    return [
        Row("hook SessionStart (receipt, SCOPE, STATE, OPEN, checks)", cap, "awb hook session-start",
            note="at most %d bytes inline (hooks.INLINE_LIMIT); a longer start goes to .claude/hook-notes/" % cap),
        Row("hook UserPromptSubmit (knowledge base block, notices)", cap, "awb hook prompt",
            note="at most %d bytes inline" % cap),
    ]


def project_rows(project: Path | None = None) -> list[Row]:
    from awb import projects

    rows = []
    rules = REPO / "seal" / "work-claude" / "CLAUDE.md"
    rows.append(Row("work rules (the work user's ~/.claude/CLAUDE.md)", _size(rules) or 0, _tilde(rules, REPO)))
    if project is not None:
        size = _size(project / "CLAUDE.md") or 0
        rows.append(Row("project CLAUDE.md (%s)" % project.name, size, project.name + "/CLAUDE.md"))
    else:
        text = projects._claude(EXAMPLE_CODE, "project", EXAMPLE_CUSTOMER)
        rows.append(Row("project CLAUDE.md (the template, kind project)", len(text.encode("utf-8")),
                        "awb/projects.py _claude"))
    rows.append(Row("the work rules again, through the @ import of the project CLAUDE.md", _size(rules) or 0,
                    "@.../seal/work-claude/CLAUDE.md", always=False,
                    note="if the client approved the external import in that project and its path still exists"))
    size, n = listing_size(REPO / "seal" / "work-claude" / "skills")
    rows.append(Row("skill listing (%d skill of the work user)" % n, size, "seal/work-claude/skills"))
    rows += _hook_rows(owner=False)
    if project is not None:
        mem = _size(Path.home() / ".claude" / "projects" / projects.memory_key(project) / "memory" / "MEMORY.md",
                    MEMORY_LINES)
        if mem:
            rows.append(Row("auto memory MEMORY.md of the project", mem, "~/.claude/projects/.../MEMORY.md"))
    return rows


def _enabled_plugins(home: Path) -> list[tuple[str, Path]]:
    """(name, install path) of each plugin the user's settings enable and the client installed."""
    try:
        enabled = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8")).get("enabledPlugins")
        installed = json.loads((home / ".claude" / "plugins" / "installed_plugins.json").read_text(
            encoding="utf-8")).get("plugins", {})
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    for key, on in sorted((enabled or {}).items()):
        if not on:
            continue
        for entry in installed.get(key) or []:
            path = entry.get("installPath") if isinstance(entry, dict) else None
            if path and entry.get("scope") == "user":
                out.append((key.split("@")[0], Path(path)))
                break
    return out


def side_rows(owner: str | None = None) -> list[Row]:
    from awb import projects

    home = _home(owner)
    rows = []
    for label, path in (("the owner's global ~/.claude/CLAUDE.md", home / ".claude" / "CLAUDE.md"),
                        ("repository CLAUDE.md", REPO / "CLAUDE.md")):
        rows.append(Row(label, _size(path) or 0, _tilde(path, home)))
    local = next((d / "CLAUDE.local.md" for d in (REPO, *REPO.parents) if (d / "CLAUDE.local.md").is_file()), None)
    main = local.parent if local is not None else REPO
    rows.append(Row("CLAUDE.local.md (this host, not in git)", (_size(local) or 0) if local else 0,
                    _tilde(local, home) if local else "missing"))
    memory = home / ".claude" / "projects" / projects.memory_key(main) / "memory" / "MEMORY.md"
    rows.append(Row("auto memory MEMORY.md (first %d lines)" % MEMORY_LINES, _size(memory, MEMORY_LINES) or 0,
                    "~/.claude/projects/<key of the checkout>/memory/MEMORY.md"))
    for name, path in _enabled_plugins(home):
        size, n = listing_size(path / "skills", name + ":")
        asize, an = listing_size(path / "agents", name + ":", kind="agent")
        rows.append(Row("plugin %s: %d skills, %d agents" % (name, n, an), size + asize, _tilde(path, home)))
    size, n = listing_size(home / ".claude" / "skills")
    if n:
        rows.append(Row("own skills (%d)" % n, size, "~/.claude/skills"))
    synced = home / ".claude" / "plugins" / "synced"
    total = count = 0
    names = []
    for plugin in sorted(synced.glob("*/*")) if synced.is_dir() else []:
        size, n = listing_size(plugin / "skills", plugin.name + ":")
        if n:
            total, count = total + size, count + n
            names.append(plugin.name)
    if count:
        rows.append(Row("account plugins of the app (%d skills: %s)" % (count, ", ".join(names)), total,
                        "~/.claude/plugins/synced",
                        note="the plugins of the claude.ai account, switched in the app, not in this repository"))
    rows += _hook_rows(owner=True)
    gate = home / ".claude" / "hooks" / "dictation_gate.py"
    size = _constant_size(gate, "INSTRUCTION")
    if size:
        rows.append(Row("hook UserPromptSubmit (dictation gate)", size, "~/.claude/hooks/dictation_gate.py",
                        always=False, note="if the message is long and dictated"))
    return rows


def _constant_size(path: Path, name: str) -> int:
    """The size of a string constant NAME of a Python file, read without running the file."""
    import ast

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeError, ValueError):
        return 0
    for node in tree.body:
        if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            return len(node.value.value.encode("utf-8"))
    return 0


def runner_rows() -> list[Row]:
    from awb import build

    header = build.HEADER.format(id="B-000", title="a task title")
    return [
        Row("home CLAUDE.md (the repository's, copied by the seal)", _size(REPO / "CLAUDE.md") or 0, "CLAUDE.md"),
        Row("prompt header (build.HEADER)", len(header.encode("utf-8")), "awb/build.py HEADER"),
    ]


def profile(kind: str, project: Path | None = None, owner: str | None = None) -> Profile:
    if kind == "project":
        return Profile(kind, project_rows(project))
    if kind == "side":
        return Profile(kind, side_rows(owner))
    if kind == "runner":
        return Profile(kind, runner_rows())
    raise ValueError("kind is one of %s" % ", ".join(KINDS))


def table(prof: Profile) -> str:
    total = prof.total or 1
    lines = ["%s session: %d bytes, about %d tokens at start (bytes / 4)" % (prof.kind, prof.total, prof.tokens),
             "",
             "| source | bytes | tokens | share | where |",
             "|---|---:|---:|---:|---|"]
    for r in sorted(prof.rows, key=lambda r: (not r.always, -r.size)):
        share = "%.1f %%" % (100.0 * r.size / total) if r.always else "if"
        lines.append("| %s | %d | %d | %s | %s |" % (r.source, r.size, r.tokens, share, r.where))
    notes = [r for r in prof.rows if r.note]
    if notes:
        lines.append("")
        lines += ["- %s: %s" % (r.source, r.note) for r in notes]
    return "\n".join(lines)


def as_json(prof: Profile) -> dict:
    return {"kind": prof.kind, "bytes": prof.total, "tokens": prof.tokens,
            "rows": [{"source": r.source, "bytes": r.size, "tokens": r.tokens, "always": r.always,
                      "where": r.where, "note": r.note} for r in prof.rows]}


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    from awb import contextlean

    argv = sys.argv[1:] if argv is None else list(argv)
    ap = SafeParser(prog="awb context", description="What a session loads at its start, by source.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("profile", help="the bytes and estimated tokens each source adds to the start of a session")
    s.add_argument("--kind", choices=KINDS, default=None, help="one kind; all three without it")
    s.add_argument("--project", metavar="CODE", default=None,
                   help="with --kind project: measure this project's own CLAUDE.md and memory (the work user)")
    s.add_argument("--json", action="store_true", help="one JSON object per kind")
    contextlean.add_parser(sub)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.cmd == "lean":
        return contextlean.run(args.word, args.json)
    folder = None
    if args.project:
        from awb import codes, config

        if not re.fullmatch(codes.TCP_PROJECT_WIDE, args.project):
            print("awb context: --project takes a project code", file=sys.stderr)
            return 2
        folder = config.paths().projects_root / args.project
        if not folder.is_dir():
            print("awb context: no folder for %s here" % args.project, file=sys.stderr)
            return 1
    kinds = [args.kind] if args.kind else list(KINDS)
    out = []
    for kind in kinds:
        prof = profile(kind, folder if kind == "project" else None)
        out.append(json.dumps(as_json(prof)) if args.json else table(prof))
    print(("\n" if args.json else "\n\n").join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
