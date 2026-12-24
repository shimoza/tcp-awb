"""`awb write out FILE [--mode mail|doc] [--scope tcp|hcs] [--request REQUEST] [--verify]`

The single checked exit of a text that leaves under the owner's name, a mail or a document (his yes of 2026-12-24,
V14 and V15). One command in place of four steps a session had to remember:

1. The blocking check of `awb write check` on FILE. A blocking tell refuses with its line. So does the block "For you,
   not part of the text": the check of a mail leaves it out, but here it would leave with the text. A file under
   reviews/ loses its exemption from the source traces, since its text goes out.
2. The Russian reading copy by awb/translate.py from exactly the text that was checked. A Russian FILE is refused: the
   master is never Russian. A copy that is there is used again only when its record (`translate.record_made`) says that
   it was made from the present text and nobody changed it since.
3. The master and its copy go into deliverables/ of the project, the folder the review, the stop hook and
   `awb xchg put` already read. A FILE that lies there (at any depth) stays where it is. The project is the one FILE
   lies in, else the one of the current folder; without one the command refuses. A file there with other content is
   replaced only when its record says that a command wrote it and nobody changed it since.
4. The whole Russian text is printed, then the result of the check and the paths of the master and the copy.

It sends nothing: no mail and no put. `awb xchg put` keeps its own rules.

The translation runs on a snapshot in <project>/reviews/.translate/out/, so nothing in deliverables/ changes before
every step passed. When no model answers, the prompt file is written (exit 3) and one line says how to go on: the
session translates along it into the file it names and runs the command again with `--verify`, which refuses when FILE
is no longer the text the prompt was made from. A FILE that changes while the command runs is refused too.

Exit codes: 0 both files are in place, 1 refused, 2 a usage or read problem, 3 no model answer (the prompt is written).
"""
from __future__ import annotations

import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

from awb import config, oserr, translate, writing

FOLDER = "deliverables"
PROG = "awb write out"


class Refused(Exception):
    """The text does not go out. The message carries no value. Exit 1."""


def _check(path: Path, text: str, mode: str, scope: str, request: Path | None) -> list[writing.Tell]:
    tells, _ = writing.check_file(path, mode, scope, request=request)
    if writing.source_exempt(path):
        tells += [t for t in writing.check_name(path.name, mode, scope) + writing.check_text(text, mode, scope)[0]
                  if t.cls == "source-trace"]
    tells += [writing.Tell(n, "owner-block", True, "this block is for him: take it out of the file and show it in the "
                                                   "reply")
              for n, line in enumerate(text.splitlines(), 1) if writing.OWNER_BLOCK_RE.match(line)]
    return tells + writing.file_trace_tells(path)


def _place(path: Path, data: bytes) -> None:
    """Write the bytes in one step: a reader sees the old file or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=path.parent)
    try:
        os.fchmod(fd, 0o640)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _free(root: Path, target: Path, what: str, data: bytes | None = None) -> None:
    """Refuse when `target` holds content that no command recorded (and that is not `data`)."""
    if not os.path.lexists(target):
        return
    if not target.is_symlink() and target.is_file():
        if (data is not None and target.read_bytes() == data) or translate.made_from(root, target) is not None:
            return
    raise Refused("%s/ already holds a file with the name of the %s and other content that this command did not write: "
                  "carry over what you need from it, move it away and run the command again; nothing was replaced"
                  % (FOLDER, what))


def _clear(stage: Path, copy: Path) -> None:
    """Take away the snapshot, its translation and the prompts and part answers of an earlier run: an answer to an
    older text must never pass for one to this text."""
    for f in (stage, copy):
        f.unlink(missing_ok=True)
    left = re.compile(re.escape(copy.name[: -len(".ru.md")]) + r"\.ru\.(?:part\d+(?:\.prompt)?|prompt|refused)\.md")
    folder = translate.prompt_folder(stage)
    if folder.is_dir():
        for f in list(folder.iterdir()):
            if left.fullmatch(f.name):
                f.unlink(missing_ok=True)


def run(file: Path, mode: str, scope: str, request: Path | None, verify: bool) -> int:
    real = Path(file).resolve()
    data = real.read_bytes()
    text = writing.read_text(real)
    root = config.scope_root(real.parent) or config.scope_root(Path.cwd())
    if root is None:
        raise Refused("this is no project: run it in the project folder, the text goes into its %s/" % FOLDER)
    root = root.resolve()
    base = root / FOLDER
    if base.resolve() != base:
        raise Refused("%s/ of the project is a link: nothing is placed through it" % FOLDER)
    if not text.strip():
        raise Refused("the file holds no text")
    if writing.language_of(text) == "ru":
        raise Refused("the text is Russian and the master never is: give the English or German text the reader gets")

    tells = _check(real, text, mode, scope, request)
    block = [t for t in tells if t.blocking]
    if block:
        for t in block:
            print("%s  %d  %s" % (t.cls, t.line, t.hint))
        print("result: %d blocking, nothing was placed" % len(block))
        return translate.EXIT_REFUSED

    master = real if base in real.parents else base / real.name
    copy = translate.target_path(master, "ru")
    if master != real:
        _free(root, master, "master", data)
    digest = translate.text_hash(text)
    reused = translate.made_from(root, copy) == digest and not copy.is_symlink()
    if reused:
        russian = copy.read_bytes()
    else:
        stage = root.joinpath(*translate.PROMPT_DIR, "out", master.relative_to(base))
        staged = translate.target_path(stage, "ru")
        if verify and not (stage.is_file() and stage.read_bytes() == data):
            raise Refused("no prompt was made from the present text: run the command without --verify")
        _free(root, copy, "Russian copy")
        if not verify:
            _clear(stage, staged)
            _place(stage, data)
        again = "%s %s --mode %s --scope %s%s --verify" % (
            PROG, shlex.quote(str(real)), mode, scope,
            " --request %s" % shlex.quote(str(Path(request).resolve())) if request is not None else "")
        results, _ = translate.translate(stage, ["ru"], mode, scope, verify, explain=True, again=again,
                                         parts=len(text) > translate.MAX_SOURCE_CHARS)
        r = results[0]
        if r.state == "prompt":
            for line in r.lines:
                print("%s: %s" % (PROG, line), file=sys.stderr)
            print("not ready, no model gave the Russian copy: translate along %s into the file it names, then run: %s"
                  % ("each of the %d prompts %s" % (r.parts, r.prompt.with_name(re.sub(
                      r"\.part\d+\.prompt\.md$", ".part<N>.prompt.md", r.prompt.name))) if r.parts else r.prompt, again))
            return translate.EXIT_PROMPT
        if r.state != "written":
            for line in r.lines:
                print("Russian  %s" % line)
            if r.prompt is not None:
                print("the model's text is %s: save it repaired as %s, then run: %s" % (r.prompt, staged, again))
            else:
                print("repair %s and run the same command again" % staged)
            print("result: the Russian copy is refused, nothing was placed")
            return translate.EXIT_REFUSED
        russian = staged.read_bytes()
        if not writing._CYRILLIC_RE.search(russian.decode("utf-8")):
            raise Refused("the reading copy is not Russian, nothing was placed")
    if real.read_bytes() != data:
        raise Refused("the file changed while the command ran, nothing was placed: run it again")
    if master != real:
        _free(root, master, "master", data)
    if not reused:
        _free(root, copy, "Russian copy")
        _place(copy, russian)
        translate.record_made(root, copy, digest)
        _clear(stage, staged)
    if master != real and not (master.is_file() and master.read_bytes() == data):
        _place(master, data)
        translate.record_made(root, master)

    cwd = Path.cwd().resolve()
    here = cwd == root or root in cwd.parents

    def shown(path: Path) -> str:
        return path.relative_to(root).as_posix() if here else str(path)

    print(russian.decode("utf-8").rstrip("\n"))
    print("\nresult: 0 blocking, %d reported" % len(tells))
    if master != real and root in real.parents:
        print("source: %s" % shown(real))
    print("master: %s" % shown(master))
    print("copy: %s%s" % (shown(copy), " (made from this text before)" if reused else ""))
    print("nothing was sent")
    return translate.EXIT_OK


def main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog=PROG, description="The last step of a text that leaves under his name: check it, make its "
                                           "Russian reading copy, put both into deliverables/ of the project and print "
                                           "the Russian text. It sends nothing.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--mode", choices=("mail", "doc"), default="doc")
    ap.add_argument("--scope", choices=writing.SCOPES, default="tcp")
    ap.add_argument("--request", type=Path, default=None,
                    help="a file with the request: a section it did not ask for is counted as reported")
    ap.add_argument("--verify", action="store_true",
                    help="no model: go on with the Russian copy the session wrote along the prompt file")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else translate.EXIT_ERROR
    try:
        return run(args.file, args.mode, args.scope, args.request, args.verify)
    except (Refused, writing.Refused) as err:
        print("%s: %s" % (PROG, err), file=sys.stderr)
        return translate.EXIT_REFUSED
    except (translate.TranslateError, writing.WritingError) as err:
        print("%s: %s" % (PROG, err), file=sys.stderr)
        return translate.EXIT_ERROR
    except OSError as err:
        print("%s: %s" % (PROG, oserr.line(err)), file=sys.stderr)
        return translate.EXIT_ERROR
