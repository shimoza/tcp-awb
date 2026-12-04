"""`awb build quick [REF]` (UX15): a short test run before the full one.

It runs, in this order and stopping at the first red stage: the import-rule tests, the test list, the repository
rules, the gate selftest and the test files of the changed modules. The test list and the repository rules are the
reasons a full check was red again and again in the build runs of 2026-11-20 to 2026-12-04 without a fault in the
changed module itself (REPO_RULES); they run in a whole working copy only. A changed module is an `awb/**.py` file that differs from the merge base with REF
(default `main`) in the commits, the working tree or as an untracked file. Its test files are `tests/test_<module>*.py`
by the name of the file and every test file that imports the module (found by reading the files). A changed test file
runs as itself. A test of REF that is gone from its file is named in a note: the full check calls it `tests lost`.
The files it ran and the time are printed. It starts no model session and writes nothing.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

IMPORT_RULES = ("tests/test_price.py::test_the_core_never_imports_the_platform_package",)
"""The node ids of the layering tests, first because a layering fault is the dearest to find late."""

REPO_RULES = (
    "tests/test_deploy.py::test_every_module_has_a_unit_or_is_listed",
    "tests/test_self_clean.py::test_capitalised_runs_in_tests_come_from_fixtures",
    "tests/test_self_clean.py::test_repository_scans_clean",
    "tests/test_generated_docs.py",
    "tests/test_codes.py::test_no_module_spells_a_code_pattern_of_its_own",
    "tests/test_cli.py::test_help_lists_every_command",
    "tests/test_cli.py::test_the_help_line_of_kb_and_review_names_every_subcommand",
    "tests/test_queue_check_once.py::test_only_the_listed_modules_call_the_name_check",
    "tests/test_suite_wallclock.py::test_every_test_with_a_wall_clock_bound_carries_the_wallclock_marker",
)
"""The tests over the whole repository that a change far from them turns red: a new module without a unit in the
deploy map, a capitalised word in a test that is not from the fixtures, a gate finding in a file, a COMMANDS.md
behind the parsers, a code pattern spelled outside awb/codes.py, a command missing in the help, a new caller of the
name check, a wall clock bound without its marker. Each was the reason of at least two red full checks in the two
weeks before 2026-12-04; the test file of the changed module never selects them."""

WHOLE = ("build/tests.json", "COMMANDS.md", "tools/gen_docs.py", "seal")
"""A working copy with these paths is whole: the test list and the repository rules run. A partial tree (an export of
awb/ and tests/ alone) has no files for them to read."""

TEST_LIST = "build/tests.json"
_RUN_NODE_RE = re.compile(r"(tests/[\w/.-]+\.py)(?:::(\w+))?")
_TEST_DEF_RE = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test_\w+)", re.M)

STAGE_LIMIT = 900


def _git(root: Path, *args: str) -> list[str] | None:
    try:
        out = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return [ln for ln in out.stdout.splitlines() if ln]


def changed_files(root: Path, ref: str = "main") -> list[str] | None:
    """The paths changed since the merge base with REF, in the working tree and untracked; None when REF is unknown."""
    base = _git(root, "merge-base", ref, "HEAD")
    if not base:
        return None
    diff = _git(root, "diff", "--name-only", "--no-renames", base[0])
    new = _git(root, "ls-files", "--others", "--exclude-standard")
    if diff is None or new is None:
        return None
    return sorted(set(diff) | set(new))


def module_of(path: str) -> str | None:
    """`awb/tcp/board.py` gives `tcp.board`, `awb/tcp/__init__.py` gives `tcp`; anything else gives None."""
    p = Path(path)
    if p.suffix != ".py" or p.parts[:1] != ("awb",) or len(p.parts) < 2:
        return None
    parts = list(p.with_suffix("").parts[1:])
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) or None


def _imports(module: str) -> re.Pattern:
    parent, _, leaf = module.rpartition(".")
    head = r"awb\." + re.escape(parent) if parent else "awb"
    dotted = re.escape(module)
    return re.compile(
        r"^[ \t]*(?:from[ \t]+awb\.%s(?:\.\w+)*[ \t]+import\b"
        r"|import[ \t]+awb\.%s\b"
        r"|from[ \t]+%s[ \t]+import\b[^\n]*?\b%s\b)" % (dotted, dotted, head, re.escape(leaf)), re.M)


def tests_for(root: Path, modules: list[str]) -> list[str]:
    """The test files of the modules: by name `tests/test_<last part>*.py` and by import."""
    tests = sorted((root / "tests").glob("test_*.py"))
    found: set[str] = set()
    for module in modules:
        leaf = module.rpartition(".")[2]
        pat = _imports(module)
        for t in tests:
            if t.name.startswith("test_" + leaf) or pat.search(t.read_text(encoding="utf-8", errors="replace")):
                found.add(t.relative_to(root).as_posix())
    return sorted(found)


def importing_tests(root: Path, paths: list[str]) -> list[str]:
    """Every file under tests/ with an `import` or `from` line of a module of `paths` (a plain scan, no run)."""
    pats = [_imports(m) for m in map(module_of, paths) if m]
    if not pats:
        return []
    found = []
    for t in sorted((root / "tests").rglob("*.py")):
        try:
            text = t.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if any(pat.search(text) for pat in pats):
            found.append(t.relative_to(root).as_posix())
    return found


def select(root: Path, files: list[str]) -> list[str]:
    modules = [m for m in map(module_of, files) if m]
    own = [f for f in files if re.fullmatch(r"tests/test_\w+\.py", f) and (root / f).is_file()]
    return sorted(set(own) | set(tests_for(root, modules)))


def is_whole(root: Path) -> bool:
    return all((root / p).exists() for p in WHOLE)


def _defs(text: str) -> set[str]:
    return set(_TEST_DEF_RE.findall(text))


def _base_ids(root: Path, ref: str) -> set[str] | None:
    """The ids of build/tests.json at the merge base with REF; None when it cannot be read."""
    base = _git(root, "merge-base", ref, "HEAD")
    if not base:
        return None
    try:
        old = subprocess.run(["git", "-C", str(root), "show", "%s:%s" % (base[0], TEST_LIST)], capture_output=True,
                             timeout=60, stdin=subprocess.DEVNULL)
        rows = json.loads(old.stdout.decode("utf-8"))["tests"] if old.returncode == 0 else None
        return {r["id"] for r in rows}
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        return None


def test_list_problems(root: Path, ref: str = "main") -> list[str]:
    """What is wrong with build/tests.json, one line each: a count that is not the length of the list (the usual
    leftover of a merge of two branches that both added rows), an id twice, a row new since REF that runs a test
    file or a test that does not exist (a row of REF is not judged: the full check refuses a change of it). No test
    is run."""
    try:
        doc = json.loads((root / TEST_LIST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["%s is not readable JSON" % TEST_LIST]
    rows = doc.get("tests") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("id"), str) for r in rows):
        return ["%s has no list of tests with ids" % TEST_LIST]
    found = []
    if doc.get("total_tests") != len(rows):
        found.append("%s: total_tests is %s, the list has %d rows (set total_tests to %d)"
                     % (TEST_LIST, doc.get("total_tests"), len(rows), len(rows)))
    seen: set[str] = set()
    twice = sorted({r["id"] for r in rows if r["id"] in seen or seen.add(r["id"])})
    if twice:
        found.append("%s: an id is there twice: %s" % (TEST_LIST, " ".join(twice[:10])))
    defs: dict[str, set[str] | None] = {}
    gone = []
    known = _base_ids(root, ref)
    for r in rows if known is not None else []:
        if r["id"] in known:
            continue
        for path, name in _RUN_NODE_RE.findall(str(r.get("run", ""))):
            if path not in defs:
                try:
                    defs[path] = _defs((root / path).read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    defs[path] = None
            if defs[path] is None or (name and name.startswith("test_") and name not in defs[path]):
                gone.append("%s runs %s" % (r["id"], path + ("::" + name if name else "")))
    if gone:
        found.append("%s: %d row(s) run a test that does not exist: %s" % (TEST_LIST, len(gone), ", ".join(gone[:5])))
    return found


def lost_tests(root: Path, ref: str = "main") -> list[str] | None:
    """The tests of the merge base with REF that are gone from their file now (removed, renamed or the file gone),
    as `tests/file.py::name`. Read from the text of the files, no test is run; None when REF is unknown."""
    base = _git(root, "merge-base", ref, "HEAD")
    if not base:
        return None
    changed = _git(root, "diff", "--name-only", "--no-renames", base[0], "--", "tests/")
    if changed is None:
        return None
    lost = []
    for path in changed:
        if not re.fullmatch(r"tests/test_\w+\.py", path):
            continue
        try:
            old = subprocess.run(["git", "-C", str(root), "show", "%s:%s" % (base[0], path)], capture_output=True,
                                 timeout=60, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            continue
        if old.returncode != 0:
            continue                    # a new file
        try:
            now = _defs((root / path).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            now = set()
        lost += ["%s::%s" % (path, n) for n in sorted(_defs(old.stdout.decode("utf-8", "replace")) - now)]
    return lost


def _run(root: Path, argv: list[str]) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=str(root), PYTHONDONTWRITEBYTECODE="1")
    try:
        out = subprocess.run(argv, cwd=str(root), env=env, capture_output=True, text=True, timeout=STAGE_LIMIT,
                             stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 1, "timed out after %d s" % STAGE_LIMIT
    except OSError as err:
        return 1, "cannot start (%s)" % (err.strerror or "error").lower()
    return out.returncode, out.stdout + out.stderr


def _pytest(root: Path, targets: list[str]) -> tuple[int, str]:
    return _run(root, [sys.executable, "-B", "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", *targets])


def _failed(text: str) -> list[str]:
    return [ln[len("FAILED "):].split(" - ")[0] for ln in text.splitlines() if ln.startswith("FAILED ")]


def quick(root: Path = ROOT, ref: str = "main", out=None) -> int:
    """Exit 0 green, 1 red, 2 REF unknown."""
    out = out or sys.stdout
    t0 = time.monotonic()
    files = changed_files(root, ref)
    if files is None:
        print("awb build quick: REF is not a branch or commit of this working copy", file=sys.stderr)
        return 2
    chosen = select(root, files)
    stages = [("import rules", lambda: _pytest(root, list(IMPORT_RULES)), list(IMPORT_RULES))]
    if is_whole(root):
        def books() -> tuple[int, str]:
            found = test_list_problems(root, ref)
            return (1 if found else 0), "; ".join(found)

        rules = [r for r in REPO_RULES if (root / r.split("::")[0]).is_file()]
        stages += [("test list", books, [TEST_LIST]),
                   ("repository rules", lambda: _pytest(root, rules), rules)]
    stages.append(("gate selftest", lambda: _run(root, [sys.executable, "-B", "-m", "awb", "gate", "--selftest"]),
                   ["awb gate --selftest"]))
    if chosen:
        stages.append(("changed modules", lambda: _pytest(root, chosen), chosen))
    ran: list[str] = []
    code = 0
    for name, go, what in stages:
        code, text = go()
        ran += what
        if code != 0:
            named = _failed(text)
            last = (text.strip().splitlines() or ["no output"])[-1]
            print("quick: red at %s: %s" % (name, ", ".join(named) if named else last), file=out)
            break
    print("quick: ran %s" % " ".join(ran), file=out)
    lost = lost_tests(root, ref) or []
    if lost:
        print("quick: note: %d test(s) of %s are gone from their file (%s%s): the full check is `red: tests lost` "
              "unless each is named as replaced (awb build widen ID --tests-replaced NODE...)"
              % (len(lost), ref, " ".join(lost[:8]), " ..." if len(lost) > 8 else ""), file=out)
    if not chosen:
        print("quick: no changed module has a test file", file=out)
    print("quick: %s in %.1f s" % ("green" if code == 0 else "red", time.monotonic() - t0), file=out)
    return 0 if code == 0 else 1
