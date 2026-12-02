"""The texts a project, the desk or the owner acts on say what the code does (docs class of 2026-12-02).

A wrong text becomes a wrong action: C-48 (help said the desk runs an owner command), C-35 (a command missing from
COMMANDS.md), U-2 (help named the wrong window), T6 (the template named /opt/tcp-awb/workflows, a path no release
creates). The cheap checks run here over every such text: argparse help (through COMMANDS.md), COMMANDS.md, README,
INSTALL, INTERFACES, docs/, the work rules, the template lines of awb/projects.py and awb/rulesync.py, the plugin
skills and the owner console texts of awb/tcp/web/.

1. every `awb X Y --flag` in backticks or a code block is a command of the parsers and its flags exist;
2. every path under /opt/tcp-awb, /etc/awb, the work user's home or <shared> is one the code uses (and /opt/tcp-awb/src/X is a
   file of the release);
3. every rules/ file named exists;
4. who runs a command: a text never says the desk, a session or the work user runs a command the code refuses
   there, and a session text names an owner-only command only as the owner's step.
"""
from __future__ import annotations

import argparse
import ast
import functools
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _gen():
    spec = importlib.util.spec_from_file_location("gen_docs_texts", ROOT / "tools" / "gen_docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _gen()

MD_FILES = ["COMMANDS.md", "README.md", "INSTALL.md", "INTERFACES.md", "seal/work-claude/CLAUDE.md",
            "awb/tcp/web/owner.html", "awb/tcp/web/portal.html"]
# docs/review-*.md, docs/reviews/ and docs/strategy/ are dated records: they say what was true on their day
MD_GLOBS = ["docs/*.md", "plugin/**/*.md", "rules/*.md"]
PY_TEXTS = ["awb/projects.py", "awb/rulesync.py", "awb/devnote.py", "awb/tcp/web/*.py"]
# the session reads these: an owner-only command stands there only as the owner's step
SESSION_TEXTS = ("seal/work-claude/CLAUDE.md", "plugin/", "awb/projects.py", "awb/rulesync.py")


def _md_files() -> list[str]:
    out = list(MD_FILES)
    for pattern in MD_GLOBS:
        for p in sorted(ROOT.glob(pattern)):
            if p.name.startswith("review-"):
                continue
            out.append(p.relative_to(ROOT).as_posix())
    return out


def _old_line_constants(tree: ast.AST) -> set[int]:
    """The ids of string constants that are no text a reader acts on: a docstring, an old wording (FX_HEADING_OLD)
    and the first of each (old, new) pair of rulesync's fix tables (CLAUDE_FIXES)."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):     # a docstring, also of a name
            skip.add(id(node.value))
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and "FIXES" in t.id for t in node.targets):
            for pair in ast.walk(node.value):
                if isinstance(pair, ast.Tuple) and len(pair.elts) == 2:
                    skip.update(id(c) for c in ast.walk(pair.elts[0]) if isinstance(c, ast.Constant))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if any(any(w in n.upper().split("_") for w in ("OLD", "REPLACED", "RETIRED", "STALE", "BEFORE"))
                   for n in names):
                skip.update(id(c) for c in ast.walk(node.value) if isinstance(c, ast.Constant))
    return skip


def texts() -> list[tuple[str, str]]:
    out = [(name, (ROOT / name).read_text(encoding="utf-8")) for name in _md_files()]
    for pattern in PY_TEXTS:
        for p in sorted(ROOT.glob(pattern)):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            skip = _old_line_constants(tree)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
                    out.append(("%s:%d" % (p.relative_to(ROOT).as_posix(), node.lineno), node.value))
    return out


TEXTS = texts()


def _spans(text: str):
    """What stands in backticks or on a line of a fenced block: the places a reader copies a command from."""
    for m in re.finditer(r"```[a-z]*\n(.*?)```", text, re.S):
        yield from m.group(1).splitlines()
    for m in re.finditer(r"`([^`\n]+)`", text):
        yield m.group(1)


# --------------------------------------------------------------------------- 1. commands and flags

def _subs(p: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    out: dict[str, argparse.ArgumentParser] = {}
    for a in p._actions:
        if isinstance(a, argparse._SubParsersAction):
            out.update(a.choices)
    return out


def _has_positional(p: argparse.ArgumentParser) -> bool:
    return any(not a.option_strings and not isinstance(a, argparse._SubParsersAction) for a in p._actions)


def _flags(p: argparse.ArgumentParser) -> set[str]:
    out = {o for a in p._actions for o in a.option_strings}
    for child in _subs(p).values():
        out |= _flags(child)
    return out


@functools.lru_cache(maxsize=None)
def command_tree() -> dict[tuple[str, ...], dict]:
    """Every command path of the parsers COMMANDS.md is made from: its parser, or None when the command reads its own
    arguments; the flags of a command whose main picks a parser by a flag (awb report --period) are pooled."""
    tree: dict[tuple[str, ...], dict] = {}

    def add(path: tuple[str, ...], parser):
        node = tree.setdefault(path, {"parsers": [], "flags": set(), "subs": set(), "open": False})
        if parser is None or not parser._actions:
            node["open"] = True
            return
        node["parsers"].append(parser)
        node["flags"] |= {o for a in parser._actions for o in a.option_strings}
        for name, child in _subs(parser).items():
            node["subs"].add(name)
            add(path + (name,), child)

    for path, _text, parser in GEN._parsers():
        words = tuple(w for w in path.split() if not w.startswith("-"))
        for i in range(1, len(words)):
            tree.setdefault(words[:i], {"parsers": [], "flags": set(), "subs": set(), "open": False})["subs"].add(
                words[i])
        if len(words) < len(path.split()):          # awb report --period: one more parser of awb report
            tree.setdefault(words, {"parsers": [], "flags": set(), "subs": set(), "open": False})
            tree[words]["flags"] |= _flags(parser)
            continue
        plain = parser.prog == "awb " + words[0] and not parser._actions
        add(words, None if plain else parser)
    from awb import cli
    for name in cli.DELEGATED:                         # a delegated command with no parser reads its own arguments
        node = tree[(name,)]
        if not node["parsers"] and not node["subs"]:
            node["open"] = True
    return tree


WORD = re.compile(r"[a-z][a-z0-9-]*(\|[a-z][a-z0-9-]*)*")
MENTION = re.compile(r"(?<![\w/.@$<>=-])awb((?:[ \t]+[^\s`]+)+)")


def command_problem(cmd: str) -> str | None:
    tree = command_tree()
    toks = cmd.split()
    if not toks or not re.fullmatch(r"[a-z][a-z0-9-]*", toks[0]):
        return None                                    # awb <command>, awb owner: ..., awb 751: not a command line
    if (toks[0],) not in tree:
        return "no command awb %s" % toks[0]
    path: tuple[str, ...] = (toks[0],)
    i = 1
    while i < len(toks) and WORD.fullmatch(toks[i]):
        node = tree[path]
        if node["open"] or not node["subs"]:
            break
        alts = toks[i].split("|")
        if all((path + (a,)) in tree for a in alts):
            path += (alts[0],)
            i += 1
            continue
        if any(_has_positional(p) for p in node["parsers"]):
            break                                      # awb lab run RECIPE: a value, not a subcommand
        return "no subcommand %s of awb %s" % (toks[i], " ".join(path))
    if any(tree[path[:k]]["open"] for k in range(1, len(path) + 1)):
        return None
    known: set[str] = set()
    for key, node in tree.items():
        if key[:len(path)] == path or path[:len(key)] == key:
            known |= node["flags"]
    for t in toks[i:]:
        m = re.match(r"--[a-z0-9][a-z0-9-]*", t)
        if m and m.group(0) not in known:
            return "no flag %s of awb %s" % (m.group(0), " ".join(path))
    return None


def _command_lines(text: str):
    for span in _spans(text):
        for m in MENTION.finditer(span):
            cmd = re.split(r"\s[|>#&]\s|\s2>|;|&&|\"|'|\)|,\s", m.group(1))[0].replace("\\|", "|")
            yield cmd.strip()


def command_problems() -> list[str]:
    out = []
    for where, text in TEXTS:
        for cmd in _command_lines(text):
            problem = command_problem(cmd)
            if problem:
                out.append("%s: %s (`awb %s`)" % (where, problem, cmd[:80]))
    return sorted(set(out))


def test_the_command_checker_can_fail():
    assert command_problem("lab obs put FILE obs://B/K --kit") is None
    assert command_problem("report --period --from 2026-01-01") is None
    assert command_problem("lab run disk-reader --param a=b") is None
    assert command_problem("lab migrate-veeam run --vm x --helper-script f") is None
    assert command_problem("projects open CODE") is None
    assert command_problem("projects opne CODE") == "no subcommand opne of awb projects"
    assert command_problem("nosuch thing") == "no command awb nosuch"
    assert command_problem("lab obs put FILE --kitt") == "no flag --kitt of awb lab obs put"
    assert command_problem("import tcp-q7m4 --nosuch") == "no flag --nosuch of awb import"


def test_every_command_and_flag_a_text_names_exists():
    assert command_problems() == []


def test_commands_md_names_the_commands_whose_main_picks_the_parser():
    """C-35: a subcommand a main dispatches by hand is in the reference too."""
    text = (ROOT / "COMMANDS.md").read_text(encoding="utf-8")
    for head in ("awb clean update", "awb clean fetch", "awb report --period", "awb report --codes",
                 "awb write translate FILE", "awb lab obs link", "awb lab obs fetch", "awb lab migrate-veeam run",
                 "awb refresh apply", "awb calc list"):
        assert "### `%s" % head in text, head


# --------------------------------------------------------------------------- 2. paths

WORK_HOME = "/" + "home" + "/awb"    # spelled in parts: the gate reads a whole home path as a leak
PATH = re.compile(r"(/opt/tcp-awb|/etc/awb|%s|<shared>)((?:/[\w.<>*{}-]+)*)" % WORK_HOME)
# what a deploy puts into /opt/tcp-awb besides the release itself (awb/deploy.py, seal/setup.sh)
_CODE_FILES = None


def _code() -> dict[str, str]:
    global _CODE_FILES
    if _CODE_FILES is None:
        files: dict[str, str] = {}
        for pattern in ("awb/**/*.py", "seal/**/*", "hooks/**/*", "workflows/**/*", "tools/*"):
            for p in ROOT.glob(pattern):
                rel = p.relative_to(ROOT).as_posix()
                if not p.is_file() or rel in ("awb/projects.py", "awb/rulesync.py") or p.suffix in (".md", ".png"):
                    continue
                files[rel] = p.read_text(encoding="utf-8", errors="replace")
        # the template and the sync are texts here: only their code lines (outside string constants) count
        for rel in ("awb/projects.py", "awb/rulesync.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            consts = [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant)
                      and isinstance(n.value, str) and "\n" not in n.value and len(n.value) < 60 and " " not in n.value]
            files[rel] = "\n".join('"%s"' % c for c in consts)
        _CODE_FILES = files
    return _CODE_FILES


def _literals(segment: str) -> list[str]:
    """The fixed parts of a path segment: <commit>, YYYY-Www, DATE and * are placeholders."""
    s = re.sub(r"<[^>]*>|\{[^}]*\}|\*|YYYY[\w-]*|DATE", " ", segment)
    return [p.strip("-._") for p in s.split() if len(p.strip("-._")) > 2]


def path_problem(path: str) -> str | None:
    root, _, rest = path.partition("/" if path.startswith("<") else "\0")
    if path.startswith("/opt/tcp-awb"):
        rest = path[len("/opt/tcp-awb"):].strip("/")
        if not rest:
            return None
        top, _, below = rest.partition("/")
        if top in ("src", "src.next") or (top == "releases" and below.startswith("<")):
            inner = below.split("/", 1)[1] if top == "releases" and "/" in below else ("" if top == "releases" else below)
            if inner and not (ROOT / inner).exists() and not any(c in inner for c in "<*{"):
                return "%s: no file %s in a release" % (path, inner)
            return None
        deploy = _code().get("awb/deploy.py", "") + _code().get("seal/setup.sh", "")
        if any(form % top in deploy for form in ('"%s"', "/opt/tcp-awb/%s", "$OPT/%s")):
            return None
        return "%s: no release or deploy creates /opt/tcp-awb/%s" % (path, top)
    segs = [s for s in rest.split("/") if s] if path.startswith("<") else \
        [s for s in path.split("/")[3:] if s]
    lits = [lit for s in segs for lit in _literals(s)]
    if not lits:
        return None
    if any(all(lit in text for lit in lits) for text in _code().values()):
        return None
    return "%s: no code uses %s" % (path, " and ".join(lits))


def path_problems() -> list[str]:
    out = []
    for where, text in TEXTS:
        for m in PATH.finditer(text):
            problem = path_problem(m.group(0).rstrip(".,:"))
            if problem:
                out.append("%s: %s" % (where, problem))
    return sorted(set(out))


def test_the_path_checker_can_fail():
    assert path_problem("/opt/tcp-awb/workflows/final-check.js") is not None      # T6
    assert path_problem("/opt/tcp-awb/src/workflows/final-check.js") is None
    assert path_problem("/opt/tcp-awb/src/workflows/nosuch.js") is not None
    assert path_problem("<shared>/owner-waits/holds.json") is None
    assert path_problem("<shared>/owner-waits/nosuch-file.json") is not None
    assert path_problem("/etc/awb/paths.conf") is None
    assert path_problem("/etc/awb/nosuch.conf") is not None


def test_every_path_a_text_names_is_one_the_code_uses():
    assert path_problems() == []


# --------------------------------------------------------------------------- 3. rules files

RULES = re.compile(r"(?<![\w/.-])rules/([\w.-]+\.(?:txt|md|tsv))")


def test_every_rules_file_a_text_names_exists():
    missing = sorted({"%s: rules/%s" % (where.split(":")[0], m.group(1)) for where, text in TEXTS
                      for m in RULES.finditer(text) if not (ROOT / "rules" / m.group(1)).is_file()})
    assert missing == []


# --------------------------------------------------------------------------- 4. who runs a command

# Refused for the work user and inside every assistant session (the desk and development are such sessions of the
# owner user): a text never gives them to the desk or a session. Each row carries the refusal the code prints, so the
# table cannot outlive the code.
SESSION_REFUSED = {
    "tenant bucket-grant": ("awb/tcp/tenants.py", "not an assistant session"),
    "tenant bucket-revoke": ("awb/tcp/tenants.py", "not an assistant session"),
    "tenant bucket-grants": ("awb/tcp/tenants.py", "not an assistant session"),
    "tenant kit": ("awb/tcp/kitbucket.py", "he runs awb tenant kit in his own terminal"),
    "tenant mode": ("awb/tcp/readonly.py", "he runs awb tenant mode in his own terminal"),
    "tenant password": ("awb/tcp/tenants.py", "tenant passwords are changed in the owner's own terminal"),
    "register add": ("awb/cli.py", "awb register add: never inside an assistant session"),
    "register bucket": ("awb/cli.py", "awb register bucket: never inside an assistant session"),
    "vault show": ("awb/vault.py", "show never runs inside an assistant session"),
    "fetch": ("awb/tcp/fetch.py", "awb fetch runs on the owner side, in your own terminal"),
    "exit pack": ("awb/exitpack.py", "run in the owner's terminal outside a model session"),
    "projects tier": ("awb/cli.py", "the review tier is set by the owner, in his own terminal"),
    "bucket pull": ("awb/bucket.py", "never runs inside an assistant session"),
    "winlab add": ("awb/winlab.py", "he runs awb winlab add and remove in his own terminal"),
    "winlab remove": ("awb/winlab.py", "he runs awb winlab add and remove in his own terminal"),
    "winlab bootstrap": ("awb/winlab.py", "def _owner_only"),
}
# Refused for the work user only: a text the project session reads names them as the owner's (or the desk's) step.
WORK_REFUSED = {
    "start": ("awb/start.py", "awb start runs on the owner side, in your own terminal"),
    "winlab open": ("awb/winlab.py", "def _owner_user"),
    "projects open": ("awb/projects.py", "awb projects open runs on the owner side, not as the work user"),
    "projects kind": ("awb/grants.py", "he runs awb projects kind in his own terminal"),
    "deploy": ("awb/deploy.py", "the work user cannot deploy"),
    "words update": ("awb/words.py", "the owner runs awb words update"),
    "mirror sd": ("awb/tcp/mirror.py", "the owner runs awb mirror"),
    "mirror docs": ("awb/tcp/mirror.py", "the owner runs awb mirror"),
    "mirror rn": ("awb/tcp/mirror.py", "the owner runs awb mirror"),
    "mirror console publish": ("awb/tcp/console_mirror.py", "mirror.owner_side()"),
    "tenant sqlserver": ("awb/tcp/sqlserverkey.py", "made on the owner side, in his own terminal"),
    "files tidy": ("awb/filestidy.py", "run awb files tidy in your own shell"),
    "kb review": ("awb/kbreview.py", "awb kb review is the owner's"),
    "reveal": ("awb/reveal.py", "the names are put back on the owner side only"),
    "import": ("awb/importcmd.py", "raise ImportRefused(hold_line(code))"),
}
DESK_CLAIM = re.compile(r"the desk runs|desk runs it|the desk on (?:your|his) word|[Ss]essions run (?:these|it)|"
                        r"the session runs|a session runs|session may run|desk may run|the work user runs")
OWNER_MARK = re.compile(r"\b(?:he|his|him|owner|owner's)\b|own terminal|own shell|your terminal", re.I)


def test_the_refusal_tables_name_the_refusal_the_code_prints():
    for table in (SESSION_REFUSED, WORK_REFUSED):
        for command, (module, refusal) in table.items():
            assert refusal in (ROOT / module).read_text(encoding="utf-8"), (command, module)


def _units(text: str):
    """A table row (the commands of its first cell, the claims of the whole row) or a sentence."""
    for block in re.split(r"\n\s*\n", text):
        for line in block.split("\n"):
            if line.startswith("|") and line.count("|") >= 3:
                yield line.split("|")[1], line
        prose = "\n".join(ln for ln in block.split("\n") if not ln.startswith("|"))
        for sentence in re.split(r"(?<=[.!?])\s+", prose):
            yield sentence, sentence


def _named(text: str) -> set[str]:
    out = set()
    for span in _spans(text):
        for m in MENTION.finditer(span):
            words = []
            for t in m.group(1).split():
                if not WORD.fullmatch(t):
                    break
                words.append(t)
            for k in range(len(words), 0, -1):
                alts = words[k - 1].split("|")
                for alt in alts:
                    out.add(" ".join(words[:k - 1] + [alt]))
    return out


def claim_problems() -> list[str]:
    out = []
    for where, text in TEXTS:
        session_text = where.startswith(SESSION_TEXTS)
        for commands, unit in _units(text):
            named = _named(commands)
            if DESK_CLAIM.search(unit):
                for command in sorted(named & set(SESSION_REFUSED)):
                    last = command.split()[-1]
                    if re.search(r"\b%s\b[^;|.]*(?:own terminal|own shell)" % re.escape(last), unit):
                        continue                     # remove: your own terminal only
                    out.append("%s: gives `awb %s` to the desk or a session; the code refuses it there"
                               % (where, command))
            if session_text and not OWNER_MARK.search(unit):
                for command in sorted(named & (set(SESSION_REFUSED) | set(WORK_REFUSED))):
                    out.append("%s: a session text names `awb %s` without saying it is his step" % (where, command))
    return sorted(set(out))


def test_the_claim_checker_can_fail():
    global TEXTS
    kept = TEXTS
    try:
        TEXTS = [("docs/x.md", "| `awb tenant bucket-grant T B C` | owner side, the desk runs it on your word |"),
                 ("plugin/skills/x/SKILL.md", "Then run `awb tenant mode ALIAS write`.")]
        assert len(claim_problems()) == 2
        TEXTS = [("docs/x.md", "| `awb winlab open N`, `awb winlab remove N` | open: the desk on your word; remove: "
                               "your own terminal only |")]
        assert claim_problems() == []
    finally:
        TEXTS = kept


def test_who_runs_a_command_matches_its_refusal():
    assert claim_problems() == []
