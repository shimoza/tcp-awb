"""The `awb` command.

COMMANDS.md lists every command with its options and what it does; `awb --help` lists the commands and
`awb NAME --help` shows the options of one. This text names the commands only, so it cannot fall behind a subcommand.

Built in: awb init, awb intake, awb register, awb spawn, awb close, awb projects, awb unlock. `awb` alone
prints the side and the lock state. `awb projects note CODE FILE --after COMMIT` holds a note for a release.

In their own module (DELEGATED below, each with main(argv)): awb check, awb gate, awb vault, awb kb, awb ledger,
awb report, awb career, awb write, awb voice, awb review, awb calc, awb hook, awb images, awb seal, awb egress,
awb bucket, awb files, awb clean, awb import, awb words, awb rules, awb wipe-learn, awb anon, awb compare, awb reveal, awb price, awb pricebook, awb cloud, awb mirror, awb refresh,
awb dataset, awb english, awb ask, awb inbox, awb xchg, awb deliverable, awb howto, awb start, awb fetch, awb paste, awb material, awb keys,
awb migrate, awb lab, awb tenant, awb api, awb service, awb board, awb web, awb owner, awb ui, awb build, awb pr,
awb deploy, awb doc, awb docs, awb pdf, awb docx, awb winlab, awb platform-status, awb codex, awb budget, awb exit, awb queue,
awb open, awb side, awb lessons, awb dev, awb desk, awb version, awb handover, awb cost, awb mcp, awb solutions, awb ux, awb state, awb host,
awb watch, awb context.

Exit codes: 0 ok, 1 findings or a file withheld, 2 usage or error.

Only `awb register list --forms` prints a written form and only `awb register keep --list` prints a kept phrase:
both are the vault side. `awb register keep PHRASE` takes any phrase and prints counts only. Every other command
prints codes, classes, counts, states and paths made of codes. Error messages of the Workbench modules carry no value by
design. An operating system error is printed by its class, its cause and its place by kind (awb/oserr.py), never by
its own text or a file name, because a file name can hold a name. A usage
error never repeats an argument. `awb register retire` names its argument only when it is a code. `awb register find`
prints a code or "no code" and only on the owner's own terminal (refused in a pipe, as the work user and inside an
assistant session, as `awb vault show` is). `awb check`
and `awb gate` print a path that carries a registered form as "file N" or with [name] in its place. They refuse to
run without a register unless --no-register is given.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import importlib
import io
import re
import sys
from collections import Counter
from pathlib import Path

from awb import oserr
from awb import codes, config, register

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2


# what argparse says before the repr of a typed value; the list of choices behind it is the program's own text
_TYPED_VALUE = re.compile(r"(invalid choice: |invalid [^:]* value: |ignored explicit argument )"
                          r".*?( \(choose from [^()]*\))?\Z", re.DOTALL)


def safe_usage(message: str) -> str:
    """A usage error of argparse without the value that was typed. The value is cut by its place in the message, never
    by its quotes: repr puts a value with an apostrophe into double quotes, and Python 3.14 lists the choices without
    quotes, so a rule on single quotes let such a value through (2026-12-12)."""
    for start in ("unrecognized arguments", "ambiguous option"):
        if message.startswith(start):
            return start
    message = _TYPED_VALUE.sub(lambda m: "%s'...'%s" % (m.group(1), m.group(2) or ""), message)
    return re.sub(r"'[^']*'", "'...'", message)


class SafeParser(argparse.ArgumentParser):
    """argparse with usage errors that never echo an argument value (awb check and awb gate use it too)."""

    def error(self, message: str):  # noqa: D401 - argparse hook
        self.print_usage(sys.stderr)
        print("%s: error: %s" % (self.prog, safe_usage(message)), file=sys.stderr)
        raise SystemExit(EXIT_ERROR)


_Parser = SafeParser


def _err(msg: str) -> int:
    print("awb: %s" % msg, file=sys.stderr)
    return EXIT_ERROR


def _exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return EXIT_OK
    if isinstance(exc.code, int):
        return exc.code
    return EXIT_ERROR


# --------------------------------------------------------------------------- commands


def _cmd_init(args, p: config.Paths) -> int:
    if getattr(args, "laptop", False):
        from awb import laptop

        print("\n".join(laptop.init_lines()))
        return EXIT_OK
    config.ensure_layout(p)
    encrypted = p.register_encrypted.exists()
    if not p.register.exists() and not encrypted:
        register.save(p.register, [])
    print("shared: %s" % p.shared)
    print("vault: %s" % p.vault)
    print("projects: %s" % p.projects_root)
    try:
        entries = register.load(p.register)
    except register.RegisterError:
        if not encrypted:
            raise
        # an encrypted register is held by the vault daemon; init leaves it as it is
        print("register: encrypted, the vault daemon cannot read it now (locked or not running)")
        return EXIT_OK
    print("register:%s %d forms of %d codes" % (" encrypted," if encrypted else "", len(entries),
                                               len(register.codes(entries))))
    return EXIT_OK


def _cmd_intake(args, p: config.Paths) -> int:
    from awb import intake

    files = [Path(f) for f in args.files] if args.files else intake.inbox_files(p)
    if not files:
        return _err("intake: no files given and the inbox is empty")
    if args.review and not (sys.stdin.isatty() and sys.stdout.isatty()):
        return _err("intake: --review opens an editor, run it in your own terminal")
    res = intake.run(files, args.customer, p, review=args.review)
    if res.unsealed:
        # the run is done; what could not be sealed stays inside the vault in plaintext
        print("awb: intake %s: %d files of this run are not sealed in the vault, see the private report"
              % (res.customer, res.unsealed), file=sys.stderr)
    states = Counter(res.states.values())
    print("intake %s: %d files, %d outputs, wiped %s"
          % (res.customer, len(res.states), len(res.outputs), intake.wiped_text(res.wiped)))
    print("states: %s" % ", ".join("%s %d" % kv for kv in sorted(states.items())))
    print("outbox: %s" % res.public_report.parent)
    print("public report: %s" % res.public_report)
    print("private report (vault side): %s" % res.private_report)
    if res.unsealed:
        return EXIT_ERROR
    return EXIT_FINDINGS if states.get("failed") else EXIT_OK


FIND_REFUSED = ("awb register: find prints to the owner's own terminal only, never to a pipe or a file, never as "
                "the work user and never inside an assistant session")


def _cmd_register_add(args, p: config.Paths) -> int:
    from awb import vault

    if vault.in_assistant_session():
        # UX10: a written form is a name; it is typed in the owner's own terminal, never in a session
        print("awb register add: never inside an assistant session; run it in your own terminal", file=sys.stderr)
        return EXIT_ERROR
    forms = args.forms
    if forms == ["-"]:
        forms = [line.rstrip("\r\n") for line in sys.stdin.readlines()]
        forms = [f for f in forms if f.strip()]
        if not forms:
            return _err("register add: no form was read from standard input")
    new = register.add_forms(p.register, args.code, args.kind, forms)
    active = sum(1 for e in register.load(p.register) if e.code == args.code and e.status == "active")
    print("added %d form(s) to %s (%d active)" % (len(forms), args.code, active))
    if args.kind == "CUST" and args.code.count("-") == 1:
        # the work side cannot read the register: its outbox folder is how awb spawn knows the code was issued
        try:
            config.make_dir(p.outbox / args.code, 0o750, shared=True)
        except OSError:
            print("register add: the outbox folder of %s could not be made; awb spawn as the work user will "
                  "refuse the code until an intake ran" % args.code, file=sys.stderr)
    from awb import backscan

    backscan.report(new, p)
    return EXIT_OK


def _cmd_register_new(args, p: config.Paths) -> int:
    from awb import intake

    if args.kind in ("PERS", "ORG", "SITE"):
        return _err("register new: %s codes are issued by the review of awb import CODE --review, never by hand"
                    % args.kind)
    if args.kind not in ("CUST", "PART"):
        return _err("register new: kind must be CUST or PART")
    entries = register.load(p.register)
    if args.parent:
        if not codes.is_code(args.parent) or args.parent.count("-") != 1:
            return _err("register new: the parent must be a top-level code")
        if args.parent not in register.codes(entries):
            return _err("register new: %s is not in the register" % args.parent)
        print(register.next_sub_code(entries, args.parent, args.kind))
    else:
        print(intake.safe_new_code(entries, args.kind, intake.issued_codes(p)))
    return EXIT_OK


def _cmd_register_list(args, p: config.Paths) -> int:
    entries = register.load(p.register)
    by_code: dict[str, list[register.Entry]] = {}
    for e in entries:
        by_code.setdefault(e.code, []).append(e)
    if not by_code:
        print("the register is empty")
        return EXIT_OK
    width = max(len(c) for c in by_code)
    print("%-*s  %-4s  %6s  %7s" % (width, "code", "kind", "active", "retired"))
    for code in sorted(by_code):
        rows = by_code[code]
        active = sum(1 for e in rows if e.status == "active")
        print("%-*s  %-4s  %6d  %7d" % (width, code, rows[0].kind, active, len(rows) - active))
        if args.forms:
            for e in rows:
                print("%*s  %-7s  %s" % (width, "", e.status, e.form))
    from awb import handles

    try:
        tokens = [h.token for h in handles.load(p)]
    except handles.HandleError as err:
        print("bucket handles: unreadable (%s)" % err)
        return EXIT_OK
    if tokens:
        print("bucket handles: %s" % ", ".join(tokens))
    return EXIT_OK


def _cmd_register_bucket(args, p: config.Paths) -> int:
    """A bucket handle (awb/handles.py): the real bucket name on standard input, the token printed."""
    from awb import handles, vault

    if vault.in_assistant_session():
        print("awb register bucket: never inside an assistant session; run it in your own terminal", file=sys.stderr)
        return EXIT_ERROR
    try:
        tok = handles.token(args.code, args.name)
        if args.drop:
            if args.form is not None:
                return _err("register bucket: --drop takes no bucket name")
            if not handles.drop(p, args.code, args.name):
                return _err("register bucket: %s is not registered" % tok)
            print("dropped %s" % tok)
            return EXIT_OK
        if args.form != "-":
            # a bucket name on the command line would stay in the shell history: it comes on standard input only
            return _err("register bucket: give - and pipe the bucket name in on standard input")
        if args.code not in register.codes(register.load(p.register)):
            return _err("register bucket: %s is not in the register" % args.code)
        lines = [line.strip() for line in sys.stdin.readlines() if line.strip()]
        if len(lines) != 1:
            return _err("register bucket: standard input holds %d bucket names, give exactly one" % len(lines))
        h = handles.add(p, args.code, args.name, lines[0])
    except handles.HandleError as err:
        return _err("register bucket: %s" % err)
    print("registered %s: the sessions write this token, the key service fills the bucket name" % h.token)
    return EXIT_OK


def _cmd_register_retire(args, p: config.Paths) -> int:
    if not codes.is_code(args.code):
        # the argument may be a form typed by mistake: it is never echoed
        return _err("register retire: the argument is not a code")
    entries = register.load(p.register)
    if args.code not in register.codes(entries):
        return _err("register retire: %s is not in the register" % args.code)
    n = register.retire(p.register, args.code)
    print("retired %d forms of %s" % (n, args.code))
    return EXIT_OK


def _cmd_register_keep(args, p: config.Paths) -> int:
    """Add a reviewed phrase to the keep list or print the list (vault side). The phrase is never echoed."""
    from awb import intake

    if args.from_project or args.token or args.file_id:
        return _register_keep_tokens(args, p)
    if args.list:
        if args.phrase is not None:
            return _err("register keep: give a phrase or --list, not both")
        try:
            phrases = intake.load_keep(p)
        except OSError:
            return _err("register keep --list: the keep list cannot be read here, "
                        "it is shown on the vault side only")
        for phrase in phrases:
            print(phrase)
        if not phrases:
            print("the keep list is empty")
        return EXIT_OK
    if args.phrase is None:
        return _err("register keep: give a phrase (or - to read it from standard input) or --list")
    phrase = args.phrase
    if phrase == "-":
        phrase = sys.stdin.readline().rstrip("\r\n")
    added, count = intake.keep_phrase(p, phrase)
    if added:
        print("kept one phrase, %d in the keep list" % count)
    else:
        print("the phrase was kept before, %d in the keep list" % count)
    return EXIT_OK


def _register_keep_tokens(args, p: config.Paths) -> int:
    """`awb register keep --from tcp-xxxx --token "name 2" [--token ...] [--file F-XXXX]`: the values behind wipe
    tokens of the project's import go on the keep list, read from the private report; nothing is typed or shown."""
    from awb import candidates, intake

    if args.phrase is not None or args.list:
        return _err("register keep: --from takes tokens, not a phrase or --list")
    if not (args.from_project and args.token):
        return _err("register keep: --from tcp-xxxx and at least one --token \"name 2\"")
    if not codes.is_project_code(args.from_project):
        return _err("register keep: a project code reads tcp-xxxx")
    try:
        added, count, missing = candidates.keep_tokens(p, args.from_project, args.token, args.file_id)
    except (candidates.ReviewError, intake.IntakeError, OSError) as err:
        return _err("register keep: %s" % err)
    if missing:
        print("not in the report as a wiped name: %s (a link or a mail address is a data code and is not kept "
              "this way)" % ", ".join(missing))
    print("kept %d new phrase(s), %d in the keep list; next: awb import %s --redo"
          % (added, count, args.from_project))
    return EXIT_OK if not missing else 1


def _cmd_register_review(args, p: config.Paths) -> int:
    from awb import candidates

    return candidates.command(args, p)


def _cmd_register_find(args, p: config.Paths) -> int:
    """The code of the entry whose form is these words, on the owner's own terminal. Refused as the work user, inside
    an assistant session and to a pipe or a file with one fixed line, as awb vault show is. Prints the code and the
    kind or "no code": never a form, a near miss or a count."""
    from awb import vault

    if config.is_work_user() or vault.in_assistant_session() or not sys.stdout.isatty():
        print(FIND_REFUSED, file=sys.stderr)
        return EXIT_ERROR
    hit = register.find_code(register.load(p.register), " ".join(args.words))
    print("%s %s" % hit if hit else "no code")
    return EXIT_OK


def _cmd_spawn(args, p: config.Paths) -> int:
    from awb import intake, ledger, projects

    customer, code, issued = args.customer, None, False
    if customer == "new":
        # one code per piece of work: the customer code is CUST- and the four characters of the project code
        if args.code:
            code = args.code
            customer = intake.project_customer_code(code) if codes.is_project_code(code) else ""
            if not codes.is_project_code(code) or not (p.outbox / customer).is_dir():
                raise projects.ProjectError("the reserved code %s was not issued with its customer" % code)
        else:
            code, customer = intake.new_pair(p)
            config.make_dir(p.outbox / customer, 0o750, shared=True)
        issued = True
    elif args.code:
        raise projects.ProjectError("--code goes with --customer new")
    elif customer is not None and customer != projects.NO_CUSTOMER:
        print("awb spawn: every project gets its own code: give --customer new or no customer", file=sys.stderr)
        return EXIT_ERROR
    from awb import tenantname

    try:
        tenant = tenantname.canonical(args.tenant)
    except tenantname.OldNameRefused as err:
        print("awb spawn: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    pr = projects.spawn(p, args.kind, args.goal, customer, p.register, args.tag or [],
                        from_outbox=args.from_outbox, tenant=tenant, code=code, new_customer=issued,
                        review_tier=args.review_tier)
    print("spawned %s (%s, customer %s): %s" % (pr.code, pr.kind, pr.customer, pr.path))
    print(pr.folder_note)
    try:  # ask 2026-12-01-tcp-xjg4-1: the real releases folder, so a review workflow starts by its scriptPath
        projects.add_releases_dir(Path(pr.path))
    except (OSError, ValueError) as err:
        print("awb spawn: .claude/settings.local.json was not written (%s); awb projects sync adds it" % err,
              file=sys.stderr)
    try:
        projects.record(p, pr, "Started %s (a %s): %s" % (pr.code, pr.kind, " ".join(args.goal.split())),
                        tags=args.tag or [])
    except ledger.LedgerError as err:
        print("awb spawn: the first ledger entry was not written (%s); add it with awb ledger add" % err,
              file=sys.stderr)
    _print_preflight(p, pr.code)
    return EXIT_OK


def preflight_checks(p: config.Paths, code: str, login: bool = False):
    """The platform boundary for the command and the session hook. `login` (the command with --login) also tests
    the admin login of each lab tenant through the key service; the hook, spawn and unpark never ask for it."""
    from awb import preflight

    if not codes.is_project_code(code):
        from awb import projects

        raise projects.ProjectError("preflight needs a project code")
    if not code.startswith("tcp-"):
        return preflight.checks(p, code, lambda *_: [preflight.Check("platform", "unknown")],
                                lambda: (_ for _ in ()).throw(OSError()))
    adapter = importlib.import_module("awb.%s.tenanttags" % DELEGATED["tenant"][0].rsplit(".", 1)[0])
    access = adapter.preflight_access
    if login:
        import functools

        access = functools.partial(adapter.preflight_access, login=True)
    return preflight.checks(p, code, access, adapter.preflight_hosts)


def _print_preflight(p: config.Paths, code: str, login: bool = False) -> int:
    from awb import preflight

    return preflight.report(code, preflight_checks(p, code, login=True) if login else preflight_checks(p, code))


def _cmd_projects_preflight(args, p: config.Paths) -> int:
    return _print_preflight(p, args.code, login=bool(args.login))


def _lock_word(probe) -> str:
    """The answer of a lock probe, or "no answer" when no daemon answers; nothing of the failure is printed."""
    try:
        return probe()
    except Exception:
        return "no answer"


def status_lines(p: config.Paths) -> list[str]:
    """`awb` without arguments (P15 of F3): the side, the lock state of the vault and the key service, and the first
    owner item of the board. Codes only: the item passes the name check of `projects.waiting`."""
    from awb import projects, vault

    def vault_state() -> str:
        state = vault.ping_state(p.check_socket)
        return vault.locked_line(state["since"]) if state["state"] == "locked" else state["state"]

    def keys_state() -> str:
        keys = importlib.import_module("awb.%s" % DELEGATED["keys"][0])      # the platform package, as xchg is
        return keys.request(keys.call_socket(), {"op": "ping"}, timeout=5)["state"]

    work = config.is_work_user()
    lines = ["side: %s" % ("work" if work else "owner"),
             "vault: %s" % _lock_word(vault_state),
             "keys: %s" % _lock_word(keys_state)]
    try:
        rows = projects.waiting(p)
    except Exception:
        rows = []
    item = next(((r["code"], t) for r in rows for t in r["owner"]), None)
    lines.append("next owner item: %s" % ("%s: %s" % item if item else "none"))
    lines.append("locked? awb unlock (owner). All commands: awb --help" if not work else "All commands: awb --help")
    return lines


def _cmd_unlock(args, p: config.Paths) -> int:
    """P14 of F3: the vault, then the key service, each through its own command; the passphrases are asked on the
    terminal and never taken as arguments."""
    if config.is_work_user():
        return _err("unlock is for the owner")
    for name in ("vault", "keys"):
        if _delegate(name, ["unlock"]) != EXIT_OK:
            return _err("unlock stopped at awb %s unlock" % name)
    return EXIT_OK


def _exchange_leftovers(code: str, folder: Path | None) -> str | None:
    """Why a project cannot close because of files in its exchange folders of the lab bucket, or None. The check
    lives in the module of the delegated command xchg, so the core reaches it the way it reaches that command."""
    try:
        xchg = importlib.import_module("awb.%s" % DELEGATED["xchg"][0])
    except ImportError:
        return None
    n = xchg.leftovers(code)
    if n is None:
        print("awb close: the exchange folders could not be checked (key service); check them in the console",
              file=sys.stderr)
        return None
    if not n:
        return None
    try:
        res = (folder / "RESOURCES.md").read_text(encoding="utf-8") if folder else ""
    except OSError:
        res = ""
    if any("%s/" % code in line and "| kept |" in line for line in res.splitlines()):
        return None
    return ("%s still holds %d file(s) in its in/ and its puts (from-session/ before 2026-12-05) in the lab bucket; "
            "fetch and delete "
            "them, mark them kept in RESOURCES.md or close with --force" % (code, n))


NO_LAB_LINES = ("has no grant of the owner", "a lab run runs from the folder of an active project")
"""What a key service that runs answers for the lab runs of a project without a tenant (awb/tcp/labadmin.py)."""


def _never_had_a_lab(code: str, p: config.Paths) -> bool:
    """A project whose kind reaches no test tenant (a query) and that holds no log of a lab run from an earlier kind:
    the key service refuses the question for its buckets, and there is nothing to check."""
    from awb import projects

    row = {r.code: r for r in projects.load(p)}.get(code)
    return row is not None and not projects.tenant_reach(row.kind) \
        and not any((Path(row.path) / "notes" / "lab-runs").glob("*"))


def _kept_buckets(code: str, p: config.Paths) -> list[str] | None:
    """The names of the buckets `awb lab run end --keep` left for the project (B-094). The owner reads the kept list
    of the vault; the work user cannot and asks the key service. None when the key service gave no answer (G10 of
    the review of 2026-11-28): the caller must not take that for "no bucket". A query that never had a lab run has none
    (`_never_had_a_lab`)."""
    from awb import labruns

    names = [r.get("name") for r in labruns.load_kept(p, code)]
    if not names and config.is_work_user():
        # `awb lab run status` prints "kept  TENANT  REGION  KIND  NAME  RUN  DATE" for each (the kind has a space)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            done = _delegate("lab", ["run", "status", "--project", code])
        if done != EXIT_OK:
            answered = any(line in err.getvalue() for line in NO_LAB_LINES)
            return [] if answered and _never_had_a_lab(code, p) else None
        names = [f[4] for f in (re.split(r"  +", line.strip()) for line in out.getvalue().splitlines())
                 if f[0] == "kept" and len(f) == 7]
    return sorted({n for n in names if isinstance(n, str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,62}", n)})


def _cmd_close(args, p: config.Paths) -> int:
    from awb import intake, ledger, projects

    if config.service_project() == args.code and not args.force:
        return _err("%s is the service project (recheck_project in the host file); close it with --force only"
                    % args.code)
    before = {r.code: r for r in projects.load(p)}.get(args.code)
    if not args.force and before is not None and before.state in projects.LIVE_STATES:
        why = _exchange_leftovers(args.code, Path(before.path))
        if why:
            return _err(why)
        kept = _kept_buckets(args.code, p)
        if kept is None:
            return _err("%s: the kept buckets of its lab runs could not be checked (key service locked or "
                        "stopped); see awb lab run status, try again or close with --force" % args.code)
        if kept:
            print("awb: %s keeps %d bucket(s) of a lab run on a test tenant; drop them or close with --force:"
                  % (args.code, len(kept)), file=sys.stderr)
            for name in kept:
                print("awb lab kept drop %s" % name, file=sys.stderr)
            return EXIT_ERROR
        bucketgrant = importlib.import_module("awb.%s.bucketgrant" % DELEGATED["tenant"][0].rsplit(".", 1)[0])
        grants = bucketgrant.close_lines(p, args.code)
        if grants:
            print("awb: %s still holds %d bucket grant(s); revoke them or close with --force:"
                  % (args.code, len(grants)), file=sys.stderr)
            for line in grants:
                print(line, file=sys.stderr)
            return EXIT_ERROR
    items = projects.open_items(before.path) if before else 0
    live = projects.live_resources(before.path) if before else 0
    if before is not None and before.state in projects.LIVE_STATES and (args.force or not (items or live)):
        # L4: the lessons of the project's own transcripts once more before the close; never stops it
        from awb import lessons
        for line in lessons.before_close(p, args.code, Path(before.path)):
            print(line)
    try:
        pr = projects.close(p, args.code, force=args.force)
    except projects.ProjectError:
        if before is not None and before.state in projects.LIVE_STATES and not args.force:
            for line in projects.open_item_lines(before.path) + projects.live_resource_lines(before.path):
                print(line, file=sys.stderr)
        raise
    if before is not None and before.state == "closed":
        print("%s was closed already%s" % (pr.code, "; " + pr.fingerprint_note if pr.fingerprint_note else ""))
        return EXIT_OK
    left = " with %d open item(s) and %d live resource(s) left" % (items, live) if (items or live) else ""
    print("closed %s%s" % (pr.code, left))
    if pr.fingerprint_note:
        print(pr.fingerprint_note)
    try:
        projects.record(p, pr, "Closed %s%s" % (pr.code, left))
    except ledger.LedgerError as err:
        print("awb close: the ledger entry was not written (%s)" % err, file=sys.stderr)
    return EXIT_OK


def _cmd_projects_list(args, p: config.Paths) -> int:
    from awb import projects, sessions

    rows = [r for r in projects.load(p) if args.all or r.state != "deleted"]
    if not rows:
        print("no projects")
        return EXIT_OK
    goals = [projects.goal_of(r.path) for r in rows]
    last = "path" if args.paths else "goal"
    print("code      kind        customer   state   created     owner     %s" % last)
    service = config.service_project()
    for i, r in enumerate(rows):
        held = sessions.owner(p, r.code) if r.state in projects.LIVE_STATES else None
        if args.paths:
            tail = r.path
        else:
            tail = projects.short_goal(goals[i])
        if r.code == service:
            tail = "[service project] " + tail
        print("%-9s %-11s %-10s %-7s %-11s %-9s %s" % (r.code, r.kind, r.customer, r.state, r.created,
                                                     sessions.short(held["session"]) if held else "-", tail))
    return EXIT_OK


def _cmd_projects_park(args, p: config.Paths) -> int:
    """Park a project (PD4). Both users may run it: it changes one register row and one line on the shared side,
    no cloud resource, no folder, no grant."""
    from awb import ledger, projects

    try:
        row, before = projects.park(p, args.code, args.reason)
    except projects.ProjectError as err:
        print("awb projects: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    if before == "parked":
        print("%s was parked already%s" % (row.code, "; the reason is updated" if args.reason else ""))
        return EXIT_OK
    print("parked %s: the board leaves its open items out; folder, grants, bucket folder and tenants stay; "
          "awb projects unpark %s brings it back" % (row.code, row.code))
    try:
        projects.record(p, row, "Parked %s" % row.code)
    except ledger.LedgerError:
        print("awb projects: the ledger entry was not written", file=sys.stderr)
    return EXIT_OK


def _cmd_projects_unpark(args, p: config.Paths) -> int:
    from awb import ledger, projects

    try:
        row, before = projects.unpark(p, args.code)
    except projects.ProjectError as err:
        print("awb projects: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    if before == "active":
        print("%s is active already" % row.code)
        _print_preflight(p, row.code)
        return EXIT_OK
    print("unparked %s: it is active again" % row.code)
    try:
        projects.record(p, row, "Unparked %s" % row.code)
    except ledger.LedgerError:
        print("awb projects: the ledger entry was not written", file=sys.stderr)
    _print_preflight(p, row.code)
    return EXIT_OK


def _cmd_projects_tier(args, p: config.Paths) -> int:
    from awb import projects, vault

    if config.is_work_user() or vault.in_assistant_session():
        print("awb projects: the review tier is set by the owner, in his own terminal", file=sys.stderr)
        return EXIT_ERROR
    try:
        row, before = projects.set_review_tier(p, args.code, args.tier)
    except projects.ProjectError as err:
        print("awb projects: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    print("%s: the review tier is %d (was %d)" % (row.code, args.tier, before))
    return EXIT_OK


def _cmd_projects_kind(args, p: config.Paths) -> int:
    from awb import grants, projects

    if not config.is_work_user():
        # the owner: the grant the key service reads (P0); the work user's row follows where he may write it
        row = next((r for r in projects.load(p) if r.code == args.code and r.state in projects.LIVE_STATES), None)
        if row is None:
            print("awb projects: %s is not an active project" % args.code, file=sys.stderr)
            return EXIT_ERROR
        given = getattr(args, "customer", None)
        if row.customer != projects.NO_CUSTOMER:
            # a session can write the row: the owner confirms the customer the grant will record
            if given is None:
                # K14: the row is information only; no ready command carries a value a session wrote
                print("grant not written: the row says %s (a session can write that row); type the customer code "
                      "yourself, from awb register or the start output, as awb projects kind %s %s --customer CODE"
                      % (row.customer, args.code, args.kind), file=sys.stderr)
                return EXIT_FINDINGS
            if given != row.customer:
                print("awb projects: --customer %s is not the customer the row of %s names; nothing was written"
                      % (given, args.code), file=sys.stderr)
                return EXIT_FINDINGS
        elif given not in (None, "", projects.NO_CUSTOMER):
            print("awb projects: %s has no customer in its row; nothing was written" % args.code, file=sys.stderr)
            return EXIT_FINDINGS
        if args.kind == projects.ASK_KIND and row.kind != projects.ASK_KIND:
            try:
                projects.ask_refusal(row)
            except projects.ProjectError as err:
                print("awb projects: %s" % err, file=sys.stderr)
                return EXIT_FINDINGS
        customer_before = grants.customer(p, args.code)
        # K4: the key token of the project's folder; a session presents it with each call to the key service, and
        # the hooks of an ask project ask the key service whether their folder's token is granted ask
        token = (projects.read_key_token(Path(row.path))
                 if projects.tenant_access(args.kind) or args.kind == projects.ASK_KIND else None)
        try:
            granted_before = grants.grant(p, args.code, args.kind, customer=row.customer)
            if token is not None:
                grants.record_token(p, args.code, token)
        except grants.GrantError as err:
            print("awb projects: %s" % err, file=sys.stderr)
            return EXIT_ERROR
        print("%s: the owner's grant is %s (was %s)%s" % (args.code, args.kind, granted_before or "none",
                                                          ": it reaches the test tenants"
                                                          if projects.tenant_access(args.kind) else
                                                          ": the owner's question session, test tenants only"
                                                          if args.kind == projects.ASK_KIND else ": no test tenant"))
        if args.kind == projects.ASK_KIND and token is None:
            print("%s: the folder holds no key token, so its checks stay those of a query until it has one and you "
                  "run awb projects kind %s ask once more" % (args.code, args.code))
        if projects.tenant_access(args.kind) and grants.token(p, args.code) is None:
            print("%s: the folder holds no key token yet, so a session of it is refused at the key service; it "
                  "writes one with its first awb cloud call, then run awb projects kind %s project once more"
                  % (args.code, args.code))
        customer_now = grants.customer(p, args.code)
        if customer_before != customer_now:
            # the customer comes from the row as it is now: a change the owner did not make shows here
            print("%s: the customer of the grant is %s (was %s)" % (args.code, customer_now,
                                                                     customer_before or "not recorded"))
        try:
            pr, before = projects.set_kind(p, args.code, args.kind)
        except (OSError, projects.ProjectError):
            return EXIT_OK
    else:
        pr, before = projects.set_kind(p, args.code, args.kind)
        if projects.tenant_access(pr.kind):
            print("%s reaches a test tenant once the owner grants it in his own terminal" % pr.code)
    if before == pr.kind:
        print("%s is %s %s already" % (pr.code, "an" if pr.kind == projects.ASK_KIND else "a", pr.kind))
        return EXIT_OK
    print("%s is now %s %s (was %s)%s" % (pr.code, "an" if pr.kind == projects.ASK_KIND else "a", pr.kind, before,
                                       ": it reaches the test tenants" if projects.tenant_access(pr.kind)
                                       else ": test tenants only, his question session"
                                       if pr.kind == projects.ASK_KIND else ": no test tenant"))
    try:
        projects.record(p, pr, "Switched %s from %s to %s" % (pr.code, before, pr.kind))
    except Exception:
        print("awb projects: the ledger entry was not written", file=sys.stderr)
    return EXIT_OK


def _cmd_projects_delete(args, p: config.Paths) -> int:
    from awb import projects, sessions

    failed = 0
    service = config.service_project()
    for code in args.codes:
        if code == service and not getattr(args, "service", False):
            failed += 1
            print("awb projects: %s is the service project (recheck_project in the host file); delete it with "
                  "--service only" % code, file=sys.stderr)
            continue
        try:
            before = {r.code: r for r in projects.load(p)}.get(code)
            pr = projects.delete(p, code, holder=lambda c: sessions.owner(p, c) is not None)
            if before is not None and before.state == "deleted":
                print("%s was deleted already" % pr.code)
                continue
            print("deleted %s: the folder is gone, the code stays registered" % pr.code)
            try:
                projects.record(p, pr, "Deleted %s" % pr.code)
            except Exception:
                print("awb projects: the ledger entry for %s was not written" % pr.code, file=sys.stderr)
        except projects.ProjectError as err:
            failed += 1
            print("awb projects: %s" % err, file=sys.stderr)
    return EXIT_FINDINGS if failed else EXIT_OK


def _cmd_projects_sync(args, p: config.Paths) -> int:
    from awb import projects, rulesync, status

    done = rulesync.sync(p, args.codes or None)
    if not done:
        print("no active project%s" % (" of these codes" if args.codes else ""))
        return EXIT_FINDINGS if args.codes else EXIT_OK
    for code, files in done:
        print("%s: %s" % (code, ("brought up to date: " + ", ".join(files)) if files else "already current"))
    for code, state in rulesync.sync_ignores(p, args.codes or None):
        if state != "current":
            print("%s: .git/info/exclude %s" % (code, "keeps disk images out of git now" if state == "added"
                                                else "cannot be written: the disk image lines are missing"))
    for code, state in rulesync.sync_settings(p, args.codes or None):
        if state != "current":
            print("%s: .claude/settings.json %s" % (code, "lets the Workflow tool read the installed workflows now"
                                                    if state == "added" else
                                                    "cannot be written: the installed workflows folder is missing"))
    paths = {r.code: r.path for r in projects.load(p)}
    for code, _files in done:
        try:
            rec = status.lines((Path(paths[code]) / status.STATE).read_text(encoding="utf-8"))
        except (KeyError, OSError, UnicodeError):
            continue
        bad = status.shape(rec.summary, rec.next)
        if bad:
            print("%s: Status: and Next: break the shape (%s): move the detail below the two lines" % (code, bad))
    return EXIT_OK


def _cmd_projects_note(args, p: config.Paths) -> int:
    """A note from development into a project (task DN): notes/from-dev/<date>-<n>.md and a notice for the prompt
    hook of its sessions."""
    from awb import devask, devnote, projects

    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        print("awb projects note: cannot read the note (%s)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    if args.owner_word is not None:
        from awb import ownerword

        try:
            text = ownerword.screened(p, text, args.owner_word)
        except (ownerword.WordError, devask.AskError) as err:
            print("awb projects note: %s" % err, file=sys.stderr)
            return EXIT_ERROR
    try:
        if args.answers and args.after is not None:
            raise projects.ProjectError("--answers and --after do not go together")
        if args.answers:
            path = devask.answer(p, args.code, args.answers, args.title, text)
        elif args.after is not None:
            path = projects.hold_note(p, args.code, args.title, text, args.after)
        else:
            path = devnote.write(p, args.code, args.title, text)
    except (devask.AskError, devnote.NoteError, projects.ProjectError) as err:
        print("awb projects note: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb projects note: cannot store the note (%s)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    if args.after is not None:
        print("%s: %s/%s held after %s" % (args.code, devnote.FOLDER, path.name, args.after))
    else:
        print("%s: %s/%s written; its next session prompt shows it" % (args.code, devnote.FOLDER, path.name))
    return EXIT_OK


def _cmd_projects_open(args, p: config.Paths) -> int:
    from awb import projects

    if args.code is None:
        return projects.pick_session(p)
    return projects.open_session(p, args.code)


def _cmd_projects_check(args, p: config.Paths) -> int:
    from awb import projects

    found = projects.unregistered(p)
    if not found:
        print("every tcp- folder under %s is a registered project" % p.projects_root)
    else:
        print("%d tcp- folder(s) that no project registered: %s" % (len(found), ", ".join(found)))
    stale, differs = _grant_findings(p)
    for code, kind in stale:
        print("%s: the owner's grant records no customer while its row names one: awb projects kind %s %s as the "
              "owner once more" % (code, code, kind))
    for code in differs:
        print("%s: its row in projects.tsv names another customer than the owner's grant" % code)
    return EXIT_FINDINGS if found or stale or differs else EXIT_OK


def _grant_findings(p: config.Paths) -> tuple[list[tuple[str, str]], list[str]]:
    """The granted active projects whose grant records no customer while the row names one (granted before
    2026-10-10), and those whose row names another customer than the grant. Codes only; the work user cannot read
    the owner's grants and is told so once."""
    from awb import grants, projects

    if not grants.readable(p):
        print("the owner's grants are not readable here: he runs awb projects check in his own terminal to compare "
              "them")
        return [], []
    recorded = grants.load(p)
    stale, differs = [], []
    for r in projects.load(p):
        if r.state not in projects.LIVE_STATES or r.code not in recorded:
            continue
        row = r.customer or projects.NO_CUSTOMER
        granted = grants.customer(p, r.code)
        if granted is None:
            if row != projects.NO_CUSTOMER:
                stale.append((r.code, recorded[r.code]["kind"]))
        elif granted != row:
            differs.append(r.code)
    return stale, differs


# --------------------------------------------------------------------------- parser


def _build() -> argparse.ArgumentParser:
    ap = _Parser(prog="awb", description="Architect Workbench")
    sub = ap.add_subparsers(dest="command", parser_class=_Parser)

    s = sub.add_parser("init", help="create the shared side, the vault side and an empty register")
    s.add_argument("--laptop", action="store_true", help="the laptop edition instead: the folder of awb clean "
                   "(AWB_LAPTOP_HOME or ~/awb-laptop) with its vault folder and an empty register")
    s.set_defaults(func=_cmd_init)

    s = sub.add_parser("intake", help="take customer material in: sanitised copies to the outbox")
    s.add_argument("--customer", required=True, metavar="CODE|new", help="a CUST code or new")
    s.add_argument("--review", action="store_true", help="stop once on the candidates and review them in an editor")
    s.add_argument("files", nargs="*", metavar="FILE", help="files to take in (default: the vault inbox)")
    s.set_defaults(func=_cmd_intake)

    reg = sub.add_parser("register", help="the register of written forms (vault side)")
    rsub = reg.add_subparsers(dest="register_command", parser_class=_Parser)
    s = rsub.add_parser("add", help="add one or more written forms to a code (owner's terminal: refused inside an "
                                    "assistant session)")
    s.add_argument("code")
    s.add_argument("kind")
    s.add_argument("forms", nargs="+", metavar="FORM",
                   help="the written forms, or - alone to read them from standard input, one per line")
    s.set_defaults(func=_cmd_register_add)
    s = rsub.add_parser("find", help="print the code and the kind of the entry whose form is these words, or "
                                     "\"no code\" (owner's terminal only: refused in a pipe, as the work user and "
                                     "inside an assistant session)")
    s.add_argument("words", nargs="+", metavar="WORD", help="the written form, as words")
    s.set_defaults(func=_cmd_register_find)
    s = rsub.add_parser("new", help="print a fresh code: CUST or PART (PERS, ORG, SITE only through --review)")
    s.add_argument("kind")
    s.add_argument("--parent", default=None, help=argparse.SUPPRESS)
    s.set_defaults(func=_cmd_register_new)
    s = rsub.add_parser("list", help="codes, kinds and counts of forms")
    s.add_argument("--forms", action="store_true", help="also print the written forms (vault side only)")
    s.set_defaults(func=_cmd_register_list)
    s = rsub.add_parser("bucket", help="register a bucket whose name carries a registered name as the token "
                                       "<bucket:CODE:NAME> (owner's terminal: the bucket name on standard input)")
    s.add_argument("code", help="the customer code (CUST-XXXX)")
    s.add_argument("name", help="the name of the token: lower case letters, digits and hyphens (backup)")
    s.add_argument("form", nargs="?", default=None, metavar="-",
                   help="- to read the bucket name from standard input")
    s.add_argument("--drop", action="store_true", help="drop the handle again")
    s.set_defaults(func=_cmd_register_bucket)
    s = rsub.add_parser("retire", help="retire every form of a code")
    s.add_argument("code")
    s.set_defaults(func=_cmd_register_retire)
    s = rsub.add_parser("keep", help="keep a reviewed phrase out of future candidates (vault side)")
    s.add_argument("phrase", nargs="?", default=None, help="the phrase or - to read it from standard input")
    s.add_argument("--list", action="store_true", help="print the kept phrases (vault side only)")
    s.add_argument("--from", dest="from_project", default=None, metavar="tcp-xxxx",
                   help="keep the values behind wipe tokens of this project's import, named with --token")
    s.add_argument("--token", action="append", default=[], metavar="\"name 2\"",
                   help="a wipe token as the session sees it ([name 2], [person 1], ...); again for more")
    s.add_argument("--file", dest="file_id", default=None, metavar="F-XXXX",
                   help="with --from: the import run that took this file (default the newest run)")
    s.set_defaults(func=_cmd_register_keep)
    s = rsub.add_parser("review", help="sort the candidates of an intake stopped by --review in an editor: mark the "
                                       "real names, the rest is kept as not a name (owner's terminal)")
    s.add_argument("customer", help="the CUST code of the stopped intake")
    s.add_argument("--report", default=None, help="a private report other than the latest of the customer")
    s.set_defaults(func=_cmd_register_review)

    for name, (_, text) in DELEGATED.items():
        sub.add_parser(name, help=text, add_help=False)

    s = sub.add_parser("spawn", help="create a sealed tcp- project: a query or a project")
    s.add_argument("kind", help="query (knowledge base, prices, no tenant), project (also the test tenants) or ask "
                                "(the owner's question session: no customer, no material, test tenants only)")
    s.add_argument("--goal", required=True)
    s.add_argument("--customer", default=None, metavar="new",
                   help="new issues the customer code with the project's four characters (CUST-XXXX for "
                        "tcp-xxxx); without it the project has no customer. An existing customer is refused: "
                        "every project gets its own code")
    s.add_argument("--code", default=None, help=argparse.SUPPRESS)
    s.add_argument("--tag", action="append", default=[])
    s.add_argument("--from-outbox", action="store_true", help="move the customer's outbox copies into input/")
    s.add_argument("--tenant", default=None, metavar="ALIAS",
                   help="the test tenant of the project: written as the tenant: line of SCOPE.md, the default of "
                        "awb lab run")
    s.add_argument("--review-tier", type=int, choices=(1, 2, 3), default=None, metavar="1|2|3",
                   help="the review tier of the project, written to its SCOPE.md: a review he asks for takes it; "
                        "a put never waits for it (default 3)")
    s.set_defaults(func=_cmd_spawn)

    s = sub.add_parser("unlock", help="unlock the vault, then the key service (owner)")
    s.set_defaults(func=_cmd_unlock)

    s = sub.add_parser("close", help="close a project: OPEN.md empty, no live resource, a ledger entry")
    s.add_argument("code")
    s.add_argument("--force", action="store_true", help="close although items or resources are left")
    s.set_defaults(func=_cmd_close)

    pr = sub.add_parser("projects", help="the project register")
    psub = pr.add_subparsers(dest="projects_command", parser_class=_Parser)
    s = psub.add_parser("list", help="list the projects with their goal")
    s.add_argument("--paths", action="store_true", help="the folder of each project instead of its goal")
    s.add_argument("--all", action="store_true", help="also the deleted projects")
    s.set_defaults(func=_cmd_projects_list)
    s = psub.add_parser("preflight", help="read-only access checks: ok, missing or unknown, then one fix line per "
                                          "command that brings a missing piece; exit 1 unless all ok")
    s.add_argument("code")
    s.add_argument("--login", action="store_true",
                   help="before a lab: also test the admin login of each lab tenant with one login through the "
                        "key service (ALIAS/admin/login); no run is opened")
    s.set_defaults(func=_cmd_projects_preflight)
    s = psub.add_parser("kind", help="switch a project between query (knowledge only), project (test tenants) and "
                                     "ask (the owner's question session; refused with a customer or material)")
    s.add_argument("code")
    s.add_argument("kind", choices=("query", "project", "ask"))
    s.add_argument("--customer", metavar="CODE",
                   help="the customer the row names; the grant is written only when it matches (needed for a "
                        "customer project)")
    s.set_defaults(func=_cmd_projects_kind)
    s = psub.add_parser("park", help="park a project that waits on the customer or rests: the board counts it apart, "
                                     "material may still come in; awb close and awb projects unpark still work")
    s.add_argument("code")
    s.add_argument("--reason", default=None, help="one short line, for example: waits on the customer")
    s.set_defaults(func=_cmd_projects_park)
    s = psub.add_parser("unpark", help="bring a parked project back to active")
    s.add_argument("code")
    s.set_defaults(func=_cmd_projects_unpark)
    s = psub.add_parser("tier", help="set the review tier of a project (owner): a review he asks for takes it, a put "
                                     "never waits for it")
    s.add_argument("code")
    s.add_argument("tier", type=int, choices=(1, 2, 3))
    s.set_defaults(func=_cmd_projects_tier)
    s = psub.add_parser("delete", help="remove the folder of closed projects; the code stays registered as deleted")
    s.add_argument("codes", nargs="+", metavar="CODE")
    s.add_argument("--service", action="store_true",
                   help="delete the project that recheck_project of the host file names")
    s.set_defaults(func=_cmd_projects_delete)
    s = psub.add_parser("open", help="start a session in a project as the work user in this terminal (owner side); "
                                     "without a code the active projects numbered with their Next: line and owner "
                                     "items, the number you type opens one")
    s.add_argument("code", nargs="?", default=None)
    s.set_defaults(func=_cmd_projects_open)
    s = psub.add_parser("check", help="find tcp- folders that no project registered")
    s.set_defaults(func=_cmd_projects_check)
    s = psub.add_parser("sync", help="bring the template lines of CLAUDE.md and STATE.md of every active project "
                                     "up to the current rules, every other line kept; the disk image lines go into "
                                     ".git/info/exclude where they are missing and the installed workflows folder "
                                     "into permissions.additionalDirectories of .claude/settings.json, every hook kept")
    s.add_argument("codes", nargs="*", metavar="CODE")
    s.set_defaults(func=_cmd_projects_sync)
    s = psub.add_parser("note", help="a note from development into a project: notes/from-dev/<date>-<n>.md, shown "
                                     "once at the next prompt of its sessions (run it as the work user)")
    s.add_argument("code")
    s.add_argument("file", metavar="FILE|-", help="the note in Markdown, - for standard input")
    s.add_argument("--title", help="one line; required without --after, otherwise defaults to development note")
    s.add_argument("--after", metavar="COMMIT", help="hold until a successful live release contains this full commit id")
    s.add_argument("--answers", metavar="FILE", help="close this project's development ask after delivering the note")
    s.add_argument("--owner-word", metavar="TEXT", help="his words: the note ends with the line owner's word: "
                                                        "\"TEXT\", TIME, which the project takes as his decision")
    s.set_defaults(func=_cmd_projects_note)
    return ap


# Commands that live in their own module. Each module has main(argv) -> exit code and parses its own options
# with cli.SafeParser. The module name is the first value, the help line the second.
DELEGATED = {
    "dev": ("devask", "requests from a project to development: ask TEXT [--blocks] [--command TEXT] [--error TEXT] [--run RUN [--call N]], reopen HANDLE --error TEXT, close --release COMMIT HANDLE..."),
    "desk": ("deskask", "requests from a project to the desk: ask TEXT [--blocks], list, close HANDLE --note TEXT [--owner-word TEXT]"),
    "version": ("version", "the live release from the deploy journal: live [COMMIT], with COMMIT whether that commit is live"),
    "open": ("opensweep", "owner decisions in this project: sweep, close with defaults"),
    "exit": ("exitpack", "local recovery packs of client memory, transcripts and excluded files (owner side)"),
    "check": ("check", "check files for names and structured data: what blocks, what warns, ignore, baseline"),
    "gate": ("gate", "the commit gate"),
    "vault": ("vault", "the vault: serve, unlock, lock, status, encrypt"),
    "kb": ("kb", "the knowledge base: add, amend, merge, how, bench, bench run|compare, recheck, renew, reclass, retag, retire, find, show, scope, "
           "expired, export, import, review, index, verify, recheck-run, recheck-watch, pattern, purge, dispute, "
           "stats, history, log-check, migrate-expiry, demand, questions, conflict"),
    "ledger": ("ledger", "the activity ledger: add, list"),
    "report": ("ledger", "reports from the ledger by customer, technology, kind or project"),
    "career": ("career", "the career log: add, update, due"),
    "write": ("writing", "check a text against the house style"),
    "voice": ("writing", "learn from a draft and the version that was sent"),
    "review": ("review", "review a deliverable: init, claims, l0, packet, pass, seal, status, show, calibrate"),
    "state": ("state", "STATE.md kept short: rotate [--keep N] moves the older dated layers to history/ and writes the Pinned block"),
    "calc": ("calc","compute with exact decimals and record it in the project: every total an offer states"),
    "hook": ("hooks", "entry points for the client hooks of working sessions"),
    "images": ("images", "pictures of the intake, held on the vault side: list, release"),
    "seal": ("seal", "checks of the seal between the vault and working sessions"),
    "watch": ("tcp.channelwatch", "awb watch channels [--json|--test]: is every channel that tells the owner something alive (mail, its delivery, the CTS alert, the host watch, the console status, the timer jobs)"),
    "host": ("hostwatch", "sudo awb host watch [--write]: the files of the seal against the live release, the awb units whose last run failed and what one side wrote and the other cannot read; awb host clients: the Claude clients of the host and the end of their logins"),
    "egress": ("egress", "the egress filter of the work user and the Ask uid: status; sudo awb egress load|enforce|count|--ask-mode; awb egress allow|revoke (the owner: one host for a limited time)"),
    "bucket": ("bucket", "the owner's bucket: sync, folder, pull, put, move"),
    "files": ("filesinv", "the files of the projects in every place without their content: inventory --host|--buckets, plan, tidy"),
    "clean": ("clean", "clean project material on the laptop, offline: docs or logs; register, init, shell, fetch, report, inventory, teach, measure, update"),
    "import": ("importcmd", "customer material into a project in one command: the bucket, the vault inbox, files or pasted text (--paste)"),
    "words": ("words", "the vocabulary of the public corpus for the intake: update (owner side)"),
    "compare": ("reportcompare", "compare two import runs by their public reports: tokens and kept words per rule, counts only"),
    "anon": ("crosscheck", "the anonymisation checked by a second model: crosscheck [log|status|confirm|refuse] (kinds, codes and lines only)"),
    "rules": ("dewords", "local rules files of this host, never committed: build-de-words (root), status"),
    "wipe-learn": ("wipelearn", "the learning loop of the wipe: status, list, ask, accept, refuse, check (codes and counts only), show (owner only)"),
    "reveal": ("reveal", "put the real names back into a finished text (owner side)"),
    "price": ("tcp.price", "live prices of T Cloud Public (TCP): find, snapshot, diff, check a sheet"),
    "pricebook": ("tcp.pricebook", "a price workbook from a specification, priced live: build, diff"),
    "cloud": ("tcp.cloud", "read-only calls to the TCP API with the owner's key"),
    "mirror": ("tcp.mirror", "public mirrors of TCP: the documentation sources and the service description"),
    "refresh": ("tcp.refresh", "the refresh: mirrors, prices, expired knowledge, projects, defaults, dataset; apply results"),
    "dataset": ("tcp.dataset", "the dataset TCP Facts: build the folder and its zip, put it into the bucket"),
    "english": ("english", "the English notes the sessions wrote: list"),
    "ask": ("tcp.ask", "questions in plain words, answered only from the checked sources (the Ask page)"),
    "inbox": ("tcp.inbox", "take a file the owner dropped into an inbox into this project"),
    "howto": ("tcp.howto", "step-by-step console how-tos as text: draft, render"),
    "pdf": ("pdf", "a PDF of a Markdown or HTML deliverable, next to it: standard fonts, selectable text; --unicode embeds a font for Cyrillic"),
    "docx": ("docx", "a Word file (.docx) of a Markdown or HTML deliverable for partners who edit with tracked changes: the structure of the PDF"),
    "xchg": ("tcp.xchg", "put a result of this project into its folder of the lab bucket"),
    "deliverable": ("deliverables", "names and versions of this project's deliverables, the file NAME-VERSION.EXT: "
                                    "list, set, bump"),
    "docs": ("tcp.docsreport", "proven errors of the TCP documentation as drafts of issues, reviewed in the owner console: "
                               "report find, draft, list, show, set, approve, drop, rework, rewrite, restore, history, "
                               "record, migrate"),
    "doc": ("tcp.doc", "public documentation of an allowed host as text, fetched on the owner's side: fetch, hosts; "
                       "clean: traces of tools, AI or the customer in a DOCX, PPTX, XLSX or PDF"),
    "start": ("start", "a piece of work in one command: register, spawn, grant, import, the open line (owner side)"),
    "fetch": ("tcp.fetch", "what a project put for you, in one folder with the names back (owner side)"),
    "material": ("material", "keep pasted text that holds no name as project material: add (inside a project folder)"),
    "paste": ("paste", "put a long terminal output into the project, masked, instead of the chat"),
    "keys": ("tcp.keys", "the key service: keys, logins and passwords of the test tenants, never shown to a session"),
    "migrate": ("tcp.migrate", "a migration to TCP in phases: inventory (Azure, VMware), obstacles, mapping, licences, estimate, plan, review"),
    "lab": ("tcp.lab", "lab recipes: a live check on a test tenant in one command (list, dry-run, run)"),
    "cost": ("tcp.billed", "billed tenant and project costs from the shared cache"),
    "mcp": ("tcp.awb_mcp", "the internal read-only MCP server: test tenants, billed cost and projects for an "
                           "assistant (serve, tools); never public"),
    "tenant": ("tcp.tenants", "test tenants: setup, password, add, snapshot, list, now, history, at, project"),
    "api": ("tcp.web.contract", "the contract of the web API: write docs/api/openapi.yaml, check it"),
    "service": ("tcp.services", "offered services: the latest service description and nothing else (check, list, update)"),
    "solutions": ("tcp.solutions", "customer-free solution packages: build, status, screen (the release screen), release"),
    "board": ("tcp.board", "the status of every active project for management, as Markdown and HTML"),
    "platform-status": ("tcp.platformstatus", "the TCP platform on the board: pull the public status page, show the "
                                              "open incidents and the next maintenances"),
    "web": ("tcp.web.publish", "publish the console page with a backup: sudo awb web publish; awb web status"),
    "owner": ("tcp.owner", "what waits on the owner in one list: awb owner status [--mail|--json|--write]"),
    "queue": ("workqueue", "open work on the owner side: add, next, done, list and one-time migrate"),
    "ux": ("ux", "counted frictions of the sessions: note TEXT, report [--since DATE]"),
    "context": ("ctxprofile", "what a session loads at its start, by source: profile [--kind project|side|runner] [--json]"),
    "handover": ("handover", "write a source-only owner hand-over before compaction"),
    "ui": ("tcp.ui", "the UI queue: submit a task, list the runs, a result note when a run ends (owner side)"),
    "lessons": ("lessons", "lesson cards from the project's own transcripts: distill CODE (the work user, in the project; awb close runs it too)"),
    "side": ("side", "side sessions of a project: start NAME --brief FILE [--model] [--effort], status, take, stop, drop"),
    "codex": ("tcp.codex", "Codex for bounded non-UI work: usage (the quota), run TASKFILE (a worktree, never a commit), status"),
    "budget": ("budget", "the model budget: show, decide, model CLASS, observe sub, statusline, credit set, sync, "
                         "share propose|accept, keys, rules show|set"),
    "build": ("build", "the self-build: the task queue (add, draft, list, status, show, answer, retry, widen, stop), "
                      "a quick test run (quick), the risk class of a diff (risk) and its runner (serve, selftest, probe)"),
    "pr": ("prtake", "take a pull request of a cloud session: rebase, awb build check, merge, push, close"),
    "deploy": ("deploy", "bring a commit live: sudo awb deploy; awb deploy --dry-run and awb deploy status as the owner"),
    "winlab": ("winlab", "the owner's Windows lab machines and their windows, for Windows migration tests only: add, "
                         "open, close, remove, bootstrap (owner side), list; run, start, status, log, stop, put, get "
                         "(a project session)"),
}


def _delegate(name: str, argv: list[str]) -> int:
    module, _ = DELEGATED[name]
    try:
        mod = importlib.import_module("awb.%s" % module)
    except Exception as err:
        # a hook that cannot be loaded never lets a prompt, a write or a tool call of a guarded user pass (exit 2,
        # awb/__main__.py); every other command fails as before. A name that one module of a release misses in
        # another is an ImportError, the most likely fault of all: it takes the same way, before the line for a
        # command that is not built
        from awb.__main__ import hook_did_not_run

        code = hook_did_not_run(argv[0]) if name == "hook" and argv else None
        if code is not None:
            return code
        if isinstance(err, ImportError):
            return _err("the command %s is not built yet" % name)
        raise
    if name in ("report", "voice"):
        argv = [name] + list(argv)
    if name == "kb" and argv[:1] == ["recheck-run"]:
        # the recheck run calls the cloud through the key service: it lives in the platform package, which the
        # core kb never imports
        mod, argv = importlib.import_module("awb.tcp.recheck"), list(argv[1:])
    if name == "kb" and argv[:1] == ["dispute"]:
        from types import SimpleNamespace

        rc = importlib.import_module("awb.tcp.recheck")
        mod, argv = SimpleNamespace(main=rc.dispute_main), list(argv[1:])
    if name == "kb" and argv[:1] == ["recheck-watch"]:
        mod, argv = importlib.import_module("awb.tcp.recheckwatch"), list(argv[1:])
    if name == "kb" and argv[:1] == ["bench"] and argv[1:2] and argv[1] in ("run", "compare", "runs", "check",
                                                                            "candidates"):
        # the model bench (a question set asked of a model); any other word after bench is a question file of
        # the find bench of awb/kb.py
        mod, argv = importlib.import_module("awb.kbbench"), list(argv[1:])
    if name == "kb" and argv[:1] == ["pattern"]:
        # pattern cards of the solution packages: their own module, the core kb never imports it
        mod, argv = importlib.import_module("awb.kbpattern"), list(argv[1:])
    if name == "kb" and hasattr(mod, "RELEASE_NOTES"):
        # the release notes under a fact are the platform's: the core kb takes their reader from here
        mod.RELEASE_NOTES = functools.partial(importlib.import_module, "awb.tcp.relnotes")
    try:
        return int(mod.main(argv))
    except SystemExit as exc:
        return _exit_code(exc)
    except Exception as err:
        # a project register that cannot be read (damaged, not UTF-8, a broken line) ended `awb owner status` and
        # `awb board show` with a traceback, while `awb projects list` says it in one line: every command with a
        # module of its own says it the same way. The hooks keep their own exits (the client reads them).
        if name != "hook" and (type(err).__module__, type(err).__name__) == ("awb.projects", "ProjectError"):
            return _err("%s (the project register %s)" % (err, config.paths().projects_register))
        raise


def main(argv: list[str] | None = None) -> int:
    """Run one `awb` command. Returns the exit code. An owner command a session hands him leaves one line in the
    owner-run log (awb/ownerrun.py), which `awb owner last` reads."""
    from awb import ownerrun

    argv = list(sys.argv[1:] if argv is None else argv)
    code = EXIT_ERROR
    try:
        code = _main(argv)
        return code
    finally:
        ownerrun.record(argv, code)


def _main(argv: list[str]) -> int:
    if argv and argv[0] in DELEGATED:
        return _delegate(argv[0], argv[1:])
    ap = _build()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    func = getattr(args, "func", None)
    if func is None:
        if not argv:
            print("\n".join(status_lines(config.paths())))
            return EXIT_OK
        ap.print_usage(sys.stderr)
        return EXIT_ERROR
    from awb import intake, projects

    try:
        return func(args, config.paths())
    except (register.RegisterError, intake.IntakeError, projects.ProjectError) as err:
        return _err(str(err))
    except OSError as err:
        return _err("%s" % oserr.line(err))


if __name__ == "__main__":
    sys.exit(main())
