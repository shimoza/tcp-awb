"""`awb write translate FILE --to de|en|ru [--to ...] [--mode mail|doc] [--scope tcp|hcs] [--model MODEL] [--parts]
[--verify] [--explain]`

The German version and his Russian reading copy of a draft are made from the accepted text in one step, never by
rewriting (the work profile of 2026-10, proposal 4: 95 requests about translation, German texts polished in 38 % of
the cases).

For each language it writes FILE.<lang>.md next to FILE (the suffix of FILE dropped: offer.md gives offer.de.md):

1. The source must be accepted: `writing.check_text` finds no blocking tell in it (a Russian source is exempt).
2. The model gets the source with fixed rules (keep every number as digits, every identifier and code block as it
   is, add nothing, drop nothing). There are two model paths and the first that is there is taken:
   a. the Ask path of the Workbench (awb/tcp/ask.py: its key, its daily budget, its model), when the key is
      readable by the user who runs the command. The work user cannot read it (/etc/awb/anthropic.key belongs to
      awb-ask).
   b. the client of the user who runs the command (tcp-bytg ask 2026-11-21-13: 67 copies were made by hand along
      prompts). A working session is a client with a login of its own, so the command starts that client once per
      language for one answer: `claude -p` with no tool, no MCP server, no slash command, no saved session, the
      rules above as its whole system prompt and the source on standard input, in the project folder (the hooks
      of a sealed host refuse a session outside a project). `--model MODEL` names its model (CLIENT_MODEL without
      it). The call carries CALL_ENV, which tells the hooks that this is one answer and not a session of the
      project: no project files at its start, no claim on the project and no hold at its stop; the receipt and
      the key check of the prompt stay. No new credential exists for this.
   With neither, or when the client gives no answer (no login, a refusal, the time limit), the command writes the
   prompt file and stops with one line, and one more line on standard error says why the client gave none. The
   session, itself a model, then translates along the prompt into FILE.<lang>.md and runs the same command with
   `--verify`.
3. `writing.keep(source, result, across=True)` proves that every number, identifier and code block is still there.
   A number word of the source counts as its value (drei Schritte and 3 steps, двадцать три and 23; ein, eine and
   один only pair with a 1 of the same paragraph, they never ask for one), and when source and translation have the
   same number of paragraphs the numbers and identifiers are compared paragraph by paragraph, so a 1 standing for an
   ein of another paragraph is found. The report says when the counts differ and the comparison runs over the whole
   file.
   A difference refuses (exit 1): the model's text goes to the prompt folder as <name>.<lang>.refused.md and
   nothing is written next to FILE; with `--verify` the session's file stays where it is and must be fixed.
   `--explain` adds, for every paragraph or line whose numbers differ, the numbers of the source and of the
   translation as the comparison reads them and those without a partner (`writing.explain`; UX review 2026-12-21,
   fix 5: four asks in a chain of tcp-q4zj guessed at the shape). Numbers are the one value this command prints.
4. `writing.check_text` on the result in the mode of the source. A blocking tell refuses (exit 1). The Russian
   reading copy is for him alone and is exempt, as it is in the stop hook.

The prompt file lies in <project>/reviews/.translate/ when FILE is in a project (so it never counts as a
deliverable), else next to FILE. The text goes to the model the sessions use anyway, so it is inside (B-089): no
content check runs over it and a registered name in it is sent as written. Messages carry kinds, counts, line numbers
and the language, never a value and never the file name.

A file over MAX_SOURCE_CHARS characters is refused unless `--parts` is given. With it the source is split at
its Markdown headings (outside code blocks) into parts of at most MAX_SOURCE_CHARS characters, a section longer than
that at its blank lines, and each part is translated on its own; the parts are joined in order and step 3 and 4 run
on the joined file against the whole source. Without a model answer for a part the prompt folder gets one prompt per
missing part (<name>.<lang>.part<N>.prompt.md, the answers <name>.<lang>.part<N>.md, parts already translated are
kept there); `--verify --parts` joins the part answers into FILE.<lang>.md when all are there, deletes them and
proves the joined file. A single paragraph over the limit stays an error: split it by hand.

A Russian copy the model made for a file of a project is recorded by the hashes of its source text and of itself in
<project>/reviews/.translate/made/ (`record_made`), so `awb write out` (awb/writeout.py) can tell a copy of the present
text from an older or an edited one. A project without a reviews/ folder (spawn makes it) gets no record. Nor does a
copy the session wrote (`--verify`): the comparison proves its facts, not which wording it was made from.

Exit codes: 0 every language written and clean, 1 refused (source not accepted, keep or check failed), 2 a usage
or read problem, 3 no model path or no answer of the client (the prompt file is written).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from awb import oserr
from awb import config, writing

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_ERROR = 2
EXIT_PROMPT = 3

NAMES = {"en": "English", "de": "German", "ru": "Russian"}
EXEMPT = ("ru",)
"""Languages whose result is not run through the writing check: his Russian reading copy never leaves."""
MAX_TOKENS = 16000
MAX_SOURCE_CHARS = 60_000
PROMPT_DIR = ("reviews", ".translate")
CLIENT_ENV = "AWB_TRANSLATE_CLIENT"
"""Names another client binary (tests); an empty value or a file that is not there means no client."""
CALL_ENV = "AWB_TRANSLATE_CALL"
"""Set to 1 in the environment of the client call: the hooks read it (awb/hooks.py `_one_answer`)."""
CLIENT_MODEL = "sonnet"
"""The alias of the model the client runs for a translation without `--model`: the current Sonnet."""
CLIENT_EFFORT = "medium"
CLIENT_TIMEOUT = 900
"""Seconds one language may take in the client; 60 000 characters of source are about 5 minutes of answer."""
REASON_CHARS = 200
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-\[\]]{0,63}")

SYSTEM = """You translate a draft of a cloud architect from {source} into {target}. The draft is accepted: translate,
never rewrite, improve or shorten it.

Rules:
- Keep the Markdown structure: the same headings, lists, tables and paragraphs in the same order.
- Keep every number as digits where the source has digits. A number the source spells as a word (two, four) is written as
  a word of the target language up to twelve (zwei Tenants, четыре сети) and as digits above. A decimal comma or
  point may follow the target language.
- Keep every identifier as it is: product and service names, region names such as eu-de, flavors, host names,
  paths, codes such as CUST-Q7M4 or tcp-q7m4, words in capitals, URLs and mail addresses.
- Keep every fenced code block and every inline code span byte for byte.
- Add nothing and drop nothing: no greeting, no note, no explanation of the translation.
- German: the polite form Sie, plain short sentences, no dash between clauses.
- Russian: a plain reading copy for the author himself.
Answer with the translated text alone."""


class TranslateError(Exception):
    """A usage, read or check problem. The message carries no value. Exit 2."""


@dataclass
class Result:
    lang: str
    state: str                     # written, refused, prompt
    out: Path | None = None
    prompt: Path | None = None
    lines: list[str] = field(default_factory=list)
    parts: int = 0                 # prompts written for parts of a long file (0: one prompt for the whole file)


def split_parts(text: str, limit: int | None = None) -> list[str]:
    """The text in parts of at most `limit` characters that join back to it exactly: cut before a Markdown heading
    (outside a fenced code block), a section longer than `limit` also at its blank lines. Raises TranslateError for
    a paragraph longer than `limit` (MAX_SOURCE_CHARS without it)."""
    limit = limit or MAX_SOURCE_CHARS
    lines = text.splitlines(keepends=True)
    inside = set()
    for a, b in writing._fences([x.rstrip("\r\n") for x in lines]):
        inside.update(range(a, b + 1))
    cuts = [i for i, x in enumerate(lines) if i and i not in inside and writing._HEADING_RE.match(x)]
    sections = ["".join(lines[a:b]) for a, b in zip([0] + cuts, cuts + [len(lines)])]
    pieces: list[str] = []
    for sec in sections:
        if len(sec) <= limit:
            pieces.append(sec)
            continue
        sec_lines = sec.splitlines(keepends=True)
        sec_inside = set()
        for a, b in writing._fences([x.rstrip("\r\n") for x in sec_lines]):
            sec_inside.update(range(a, b + 1))
        para_cuts = [i for i in range(1, len(sec_lines)) if i not in sec_inside and not sec_lines[i - 1].strip()
                     and sec_lines[i].strip()]
        for a, b in zip([0] + para_cuts, para_cuts + [len(sec_lines)]):
            para = "".join(sec_lines[a:b])
            if len(para) > limit:
                raise TranslateError("a paragraph is longer than %d characters: split it by hand" % limit)
            pieces.append(para)
    parts: list[str] = []
    for piece in pieces:
        if parts and len(parts[-1]) + len(piece) <= limit:
            parts[-1] += piece
        else:
            parts.append(piece)
    return parts or [text]


def join_parts(sources: list[str], results: list[str]) -> str:
    """The translations of the parts in order, with a blank line between two parts where the source has one."""
    out = ""
    for i, r in enumerate(results):
        if i:
            out += "\n\n" if re.search(r"\n[ \t]*\n$", sources[i - 1]) else "\n"
        out += r.strip("\n")
    return out + "\n"


def target_path(path: Path, lang: str) -> Path:
    """FILE.<lang>.md next to FILE: offer.md gives offer.de.md, notes gives notes.de.md."""
    path = Path(path)
    stem = path.name[: -len(path.suffix)] if path.suffix else path.name
    return path.with_name("%s.%s.md" % (stem, lang))


def _project_root(path: Path) -> Path | None:
    return config.scope_root(path.parent)


def prompt_folder(path: Path) -> Path:
    root = _project_root(Path(path).resolve())
    return root.joinpath(*PROMPT_DIR) if root is not None else Path(path).resolve().parent


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _made_file(root: Path, path: Path) -> Path:
    rel = Path(path).relative_to(root)
    return root.joinpath(*PROMPT_DIR, "made", rel.parent, rel.name + ".json")


def record_made(root: Path, path: Path, source: str = "") -> None:
    """Remember the bytes a command just wrote to `path` in the project `root` and, for a Russian copy, the hash of the
    text it was made from."""
    path = Path(path)
    _write(_made_file(root, path), json.dumps({"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                               "source": source}) + "\n")


def made_from(root: Path, path: Path) -> str | None:
    """The source hash of the record of `path` ("" when it has none), or None when no command recorded the file or it
    changed since."""
    try:
        rec = json.loads(_made_file(root, path).read_text(encoding="utf-8"))
        same = rec["sha256"] == hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return str(rec["source"]) if same else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def build_prompt(text: str, source: str, lang: str) -> tuple[str, str]:
    """(system, user) of the model call."""
    return SYSTEM.format(source=NAMES[source], target=NAMES[lang]), text


def prompt_text(system: str, user: str, out: Path, verify: str) -> str:
    return ("# Translation prompt\n\nWrite the translation into `%s`, then run `%s`.\n\n## Instructions\n\n%s\n\n"
            "## Source\n\n~~~~~~~~~~ text\n%s\n~~~~~~~~~~\n" % (out, verify, system, user.rstrip("\n")))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=path.parent)
    try:
        os.fchmod(fd, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------- the model


def _ask_module():
    """awb.tcp.ask, the Ask path of the platform, or None. Imported by name: the core runs without the platform
    package (tests/test_price.py), and without it there is no model path."""
    try:
        return importlib.import_module("awb.tcp.ask")
    except Exception:
        return None


def default_sender():
    """(sender, key) of the Ask path when its key is readable here, else None. Tests replace it."""
    ask = _ask_module()
    if ask is None:
        return None
    try:
        key = ask.read_key()
    except Exception:
        return None
    return ask.post, key


def _screen(text: str) -> None:
    """No content check (B-089: the source goes to the model the sessions use anyway). The function stays for the
    callers."""


class ClientFailed(Exception):
    """The client gave no translation. The message says why in plain words and carries no text of the draft."""


@dataclass
class ClientModel:
    """The second model path: the client of the user who runs the command, started for one answer."""
    client: str
    model: str = CLIENT_MODEL
    timeout: int = CLIENT_TIMEOUT

    def argv(self, system: str) -> list[str]:
        """One answer and nothing else: no tool (`--tools ""`), no MCP server, no skill or command, no settings
        file of the user or the project (the managed settings and their hooks apply as always), no saved session,
        `system` in place of the client's own system prompt, one JSON object at the end."""
        return [self.client, "-p", "--model", self.model, "--effort", CLIENT_EFFORT, "--tools", "",
                "--system-prompt", system, "--strict-mcp-config", "--disable-slash-commands",
                "--no-session-persistence", "--setting-sources", "", "--output-format", "json"]

    def ask(self, system: str, user: str, cwd: Path) -> str:
        """The text of the client's answer. Raises ClientFailed with the reason when there is none."""
        try:
            from awb import side

            env = side._environment()
        except Exception:
            env = dict(os.environ)
        env[CALL_ENV] = "1"
        try:
            r = subprocess.run(self.argv(system), input=user.encode("utf-8"), cwd=str(cwd), env=env,
                               capture_output=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise ClientFailed("no answer within %d seconds" % self.timeout) from None
        except OSError as err:
            raise ClientFailed("the client did not start (%s)" % type(err).__name__) from None
        try:
            answer = json.loads(r.stdout.decode("utf-8", errors="replace"))
        except ValueError:
            answer = None
        if isinstance(answer, list):                     # an older client prints every message: the result is last
            answer = next((a for a in reversed(answer) if isinstance(a, dict) and a.get("type") == "result"), None)
        if not isinstance(answer, dict):
            raise ClientFailed("exit %d and no answer the command can read" % r.returncode)
        text = answer.get("result")
        text = text if isinstance(text, str) else ""
        if answer.get("is_error"):
            # the client puts its own error line where the answer would be (a lapsed login, a spent limit)
            said = " ".join(text.split())[:REASON_CHARS]
            raise ClientFailed("the client ended with an error%s" % (": " + said if said else ""))
        if r.returncode != 0 or answer.get("subtype") != "success":
            # an answer that may hold text of the draft: the exit code alone
            raise ClientFailed("the client ended with exit %d and no finished answer" % r.returncode)
        if answer.get("stop_reason") in ("refusal", "max_tokens"):
            raise ClientFailed("the model gave no full translation (%s)" % answer.get("stop_reason"))
        if not text.strip():
            raise ClientFailed("the model answered with no text")
        return text.strip() + "\n"


def default_client(model: str | None = None) -> ClientModel | None:
    """The client of this user as a model path, or None when there is no client binary. Tests replace it or name
    a planted client with CLIENT_ENV."""
    named = os.environ.get(CLIENT_ENV)
    c = named if named is not None else (shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude"))
    if not c or not os.path.isfile(c) or not os.access(c, os.X_OK):
        return None
    return ClientModel(c, model or CLIENT_MODEL, CLIENT_TIMEOUT)


def ask_model(system: str, user: str, sender, key) -> str:
    """The text of the model's answer, counted against the daily budget of the Ask path."""
    ask = _ask_module()
    if ask is None:
        raise TranslateError("the Ask path is not installed, so no model can be asked")
    left_q, left_t = ask.budget_left()
    if left_q <= 0 or left_t <= 0:
        raise TranslateError("the daily budget of the Ask path is used up; it resets at midnight")
    tokens = 0
    try:
        resp = sender({"model": ask.MODEL, "max_tokens": MAX_TOKENS, "output_config": {"effort": ask._effort()},
                       "system": system,
                       "messages": [{"role": "user", "content": user}]}, key)
        usage = resp.get("usage") or {}
        tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    except ask.AskError as err:
        raise TranslateError(str(err)) from None
    finally:
        try:
            ask.spend(tokens, questions=1)
        except OSError:
            pass
    if resp.get("stop_reason") in ("refusal", "max_tokens"):
        raise TranslateError("the model gave no full translation (%s)" % resp.get("stop_reason"))
    text = "\n\n".join(b.get("text", "") for b in resp.get("content") or [] if b.get("type") == "text").strip()
    if not text:
        raise TranslateError("the model answered with no text")
    return text + "\n"


# --------------------------------------------------------------------------- the proof


def _keep_lines(source: str, result: str, explain: bool = False) -> tuple[bool, list[str]]:
    kept = writing.keep(source, result, across=True)
    lines = writing.keep_lines(kept)
    if explain and not all(k.same for k in kept if k.kind == "number"):
        lines += writing.explain(source, result, across=True)
    lines = [line.replace("BEFORE", "the source").replace("AFTER", "the translation") for line in lines]
    n_src, n_out = writing.paragraph_counts(source, result)
    lines.append("paragraphs  %d in both, numbers and identifiers compared one by one" % n_src if n_src == n_out
                 else "paragraphs  %d in the source, %d in the translation: numbers and identifiers compared over "
                      "the whole file" % (n_src, n_out))
    return all(k.same for k in kept), lines


def _check_lines(result: str, lang: str, mode: str, scope: str) -> tuple[bool, list[str]]:
    if lang in EXEMPT:
        return True, ["check  exempt: the %s reading copy is for him alone" % NAMES[lang]]
    tells, _ = writing.check_text(result, mode, scope)
    block = [t for t in tells if t.blocking]
    lines = ["%s  %d  %s" % (t.cls, t.line, t.hint) for t in block]
    lines.append("check  %d blocking" % len(block))
    return not block, lines


def _part_name(out: Path, lang: str, k: int, suffix: str) -> str:
    """<name>.<lang>.part<k><suffix>: the prompt or the answer of one part of a long file."""
    return "%s.%s.part%d%s" % (out.name[: -len(".%s.md" % lang)], lang, k, suffix)


def _verify_cmd(path: Path, lang: str, mode: str, scope: str, parts: bool) -> str:
    return "awb write translate %s --to %s --mode %s --scope %s%s --verify" % (
        path, lang, mode, scope, " --parts" if parts else "")


def _join_part_files(path: Path, out: Path, lang: str, chunks: list[str]) -> Result | None:
    """With every part answer of the session in the prompt folder: join them into FILE.<lang>.md and delete them
    and their prompts. A Result when only some are there, None otherwise."""
    folder = prompt_folder(path)
    files = [folder / _part_name(out, lang, k, ".md") for k in range(1, len(chunks) + 1)]
    there = [f for f in files if f.is_file()]
    if not there:
        return None
    if len(there) < len(files):
        return Result(lang, "refused", lines=["%d of %d parts of the %s version are there: write the rest first"
                                              % (len(there), len(files), NAMES[lang])])
    try:
        texts = [writing.read_text(f) for f in files]
    except (OSError, writing.WritingError):
        return Result(lang, "refused", lines=["a part of the %s version is not text: write it again" % NAMES[lang]])
    _write(out, join_parts(chunks, texts))
    for k, f in enumerate(files, 1):
        for gone in (f, folder / _part_name(out, lang, k, ".prompt.md")):
            try:
                gone.unlink()
            except FileNotFoundError:
                pass
    return None


def _write_prompts(path: Path, out: Path, lang: str, mode: str, scope: str, system: str, chunks: list[str],
                   got: dict[int, str], again: str | None = None) -> Result:
    """The prompt of every part without an answer and the answers there are, in the prompt folder."""
    folder = prompt_folder(path)
    first = None
    missing = 0
    for k, chunk in enumerate(chunks, 1):
        answer = folder / _part_name(out, lang, k, ".md")
        if k in got:
            _write(answer, got[k])
            continue
        prompt = folder / _part_name(out, lang, k, ".prompt.md")
        _write(prompt, prompt_text(system, chunk, answer, again or _verify_cmd(path, lang, mode, scope, True)))
        first = first or prompt
        missing += 1
    return Result(lang, "prompt", out=out, prompt=first, parts=missing)


def translate_one(path: Path, source: str, src_lang: str, lang: str, mode: str, scope: str, verify: bool,
                  model, chunks: list[str] | None = None, explain: bool = False,
                  again: str | None = None) -> Result:
    out = target_path(path, lang)
    many = chunks is not None and len(chunks) > 1
    if verify:
        if many:
            partial = _join_part_files(path, out, lang, chunks)
            if partial is not None:
                return partial
        try:
            result = writing.read_text(out)
        except (OSError, writing.WritingError):
            return Result(lang, "refused", lines=["the %s version is not there or not text: write it first"
                                                  % NAMES[lang]])
    elif many:
        system, _ = build_prompt(source, src_lang, lang)
        got: dict[int, str] = {}
        for k, chunk in enumerate(chunks, 1):
            if model is None:
                break
            if isinstance(model, ClientModel):
                try:
                    got[k] = model.ask(system, chunk, _project_root(path.resolve()) or path.resolve().parent)
                except ClientFailed as err:
                    failed = _write_prompts(path, out, lang, mode, scope, system, chunks, got, again)
                    failed.lines = ["the client gave no %s translation of part %d of %d: %s"
                                    % (NAMES[lang], k, len(chunks), err)]
                    return failed
            else:
                got[k] = ask_model(system, chunk, *model)
        if len(got) < len(chunks):
            return _write_prompts(path, out, lang, mode, scope, system, chunks, got, again)
        result = join_parts(chunks, [got[k] for k in range(1, len(chunks) + 1)])
    else:
        system, user = build_prompt(source, src_lang, lang)
        folder = prompt_folder(path)
        if model is None:
            prompt = folder / ("%s.%s.prompt.md" % (out.name[: -len(".%s.md" % lang)], lang))
            _write(prompt, prompt_text(system, user, out, again or _verify_cmd(path, lang, mode, scope, False)))
            return Result(lang, "prompt", out=out, prompt=prompt)
        if isinstance(model, ClientModel):
            try:
                result = model.ask(system, user, _project_root(path.resolve()) or path.resolve().parent)
            except ClientFailed as err:
                # no answer: the session translates along the prompt, as with no model path at all
                failed = translate_one(path, source, src_lang, lang, mode, scope, verify, None, explain=explain,
                                       again=again)
                failed.lines = ["the client gave no %s translation: %s" % (NAMES[lang], err)]
                return failed
        else:
            result = ask_model(system, user, *model)
    kept, lines = _keep_lines(source, result, explain)
    if not kept:
        if not verify:
            refused = prompt_folder(path) / ("%s.%s.refused.md" % (out.name[: -len(".%s.md" % lang)], lang))
            _write(refused, result)
            return Result(lang, "refused", prompt=refused, lines=lines)
        return Result(lang, "refused", out=out, lines=lines)
    clean, more = _check_lines(result, lang, mode, scope)
    if not verify:
        _write(out, result)
    return Result(lang, "written" if clean else "refused", out=out, lines=lines + more)


def translate(path: Path, langs: list[str], mode: str = "doc", scope: str = "tcp", verify: bool = False,
              model=None, client_model: str | None = None, parts: bool = False,
              explain: bool = False, again: str | None = None) -> tuple[list[Result], list[str]]:
    """(results, notes). `model` is (sender, key) of the Ask path or a ClientModel; None asks `default_sender`
    and then `default_client` (with `client_model` as its model) unless `verify` is set. `parts` splits a long
    source at its headings (`split_parts`) and translates each part on its own. `explain` adds both number lists
    of every place whose numbers differ to the lines of a refused result. `again` is the command a prompt file names
    in place of the one with `--verify`. Raises TranslateError for
    a usage, read or check problem and writing.Refused when the source is not accepted."""
    path = Path(path)
    langs = list(dict.fromkeys(langs))
    for lang in langs:
        if lang not in writing.LANGUAGES:
            raise TranslateError("the language must be one of %s" % ", ".join(writing.LANGUAGES))
    try:
        source = writing.read_text(path)
    except OSError as err:
        raise TranslateError("the file cannot be read (%s)" % type(err).__name__) from None
    if len(source) > MAX_SOURCE_CHARS and not parts:
        raise TranslateError("the file is longer than %d characters: run the command with --parts"
                             % MAX_SOURCE_CHARS)
    chunks = split_parts(source) if parts else None
    src_lang = writing.language_of(source)
    if src_lang in langs:
        raise TranslateError("the source is already in %s" % NAMES[src_lang])
    notes = ["source  %s" % NAMES[src_lang]]
    if chunks is not None and len(chunks) > 1:
        notes.append("parts  %d, split at headings, checked as the joined file" % len(chunks))
    if src_lang not in EXEMPT:
        tells, _ = writing.check_text(source, mode, scope)
        block = sum(1 for t in tells if t.blocking)
        if block:
            raise writing.Refused("the source is not accepted: %d blocking tells, run awb write check on it and fix "
                                  "them first; nothing was translated" % block)
    if not verify:
        model = model if model is not None else default_sender()
        model = model if model is not None else default_client(client_model)
        if isinstance(model, ClientModel):
            notes.append("model  %s through the client of this user" % model.model)
    results = [translate_one(path, source, src_lang, lang, mode, scope, verify, model, chunks, explain, again)
               for lang in langs]
    real = path.resolve()
    root = _project_root(real)
    if root is not None and not verify and (root / PROMPT_DIR[0]).is_dir() \
            and root.joinpath(*PROMPT_DIR) not in real.parents:
        for r in results:
            if r.state == "written" and r.lang in EXEMPT:
                try:
                    record_made(root, target_path(real, r.lang), text_hash(source))
                except OSError:
                    pass                    # the copy is there; without a record `awb write out` makes it again
    return results, notes


def main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    prog = "awb write translate"
    ap = SafeParser(prog=prog, description="Make the German, English or Russian version of an accepted draft in "
                                           "one step and prove that every fact is kept.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--to", action="append", choices=writing.LANGUAGES, required=True)
    ap.add_argument("--mode", choices=("mail", "doc"), default="doc")
    ap.add_argument("--scope", choices=writing.SCOPES, default="tcp")
    ap.add_argument("--model", metavar="MODEL", default=None,
                    help="the model of the client when the translation runs through it (default %s); the Ask path "
                         "keeps its own model" % CLIENT_MODEL)
    ap.add_argument("--parts", action="store_true",
                    help="a file over %d characters: split it at its headings, translate each part and check the "
                         "joined file" % MAX_SOURCE_CHARS)
    ap.add_argument("--verify", action="store_true",
                    help="no model: prove the translation the session wrote next to the file")
    ap.add_argument("--explain", action="store_true",
                    help="on a refusal on numbers: the numbers of the source and of the translation for every place "
                         "that differs, as the comparison reads them")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_ERROR
    try:
        if args.model is not None and not MODEL_RE.fullmatch(args.model):
            raise TranslateError("MODEL is a model alias or id: letters, digits, dots and hyphens")
        results, notes = translate(args.file, args.to, args.mode, args.scope, args.verify, client_model=args.model,
                                   parts=args.parts, explain=args.explain)
    except writing.Refused as err:
        print("%s: %s" % (prog, err), file=sys.stderr)
        return EXIT_REFUSED
    except (TranslateError, writing.WritingError) as err:
        print("%s: %s" % (prog, err), file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("%s: %s" % (prog, oserr.line(err)), file=sys.stderr)
        return EXIT_ERROR
    prompts = [r for r in results if r.state == "prompt"]
    for r in prompts:
        for line in r.lines:                # why the client gave no answer; standard output keeps its one line
            print("%s: %s" % (prog, line), file=sys.stderr)
    if prompts:
        # no model path: one line, nothing else (the rest of the languages wait for --verify the same way)
        where = ("%s/" % "/".join(PROMPT_DIR) if prompts[0].prompt is not None
                 and prompts[0].prompt.parent.name == PROMPT_DIR[-1] else "the folder of the file")
        names = ", ".join(("<file>.%s.part<N>.prompt.md (%d)" % (r.lang, r.parts)) if r.parts
                          else "<file>.%s.prompt.md" % r.lang for r in prompts)
        many = len(prompts) > 1 or any(r.parts > 1 for r in prompts)
        print("no model path for this user: the prompt%s %s in %s as %s; translate along each, then run this "
              "command again with --verify%s" % ("s" if many else "", "are" if many else "is", where, names,
                                                 " --parts" if any(r.parts for r in prompts) else ""))
        return EXIT_PROMPT
    for line in notes:
        print(line)
    refused = False
    for r in results:
        name = NAMES[r.lang]
        for line in r.lines:
            print("%s  %s" % (name, line))
        if r.state == "written":
            print("%s  %s next to the source as <file>.%s.md, every number, identifier and code block kept"
                  % (name, "proved" if args.verify else "written", r.lang))
        else:
            hint = ("" if args.explain or not any(x.startswith("numbers  differ") for x in r.lines)
                    else "; --explain prints both number lists")
            print("%s  refused%s%s" % (name, ", the model's text is in the prompt folder" if r.prompt else "", hint))
            refused = True
    return EXIT_REFUSED if refused else EXIT_OK
