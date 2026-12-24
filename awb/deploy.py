"""`sudo awb deploy`: one command that brings a commit of the repository live (T1, INTERFACES.md "The deploy").

    sudo awb deploy [--dry-run] [--all] [--only UNIT...] [--restart] [--to COMMIT | --rollback | --task ID]
                    [--mirrors DIR...] [--wait-build] [--force]
    sudo awb deploy --task ID       the green commit of a build task: fetch main.git, fast-forward the owner's main,
                                    deploy that commit (self-build SB4)
    awb deploy --dry-run            the plan without root, as the owner
    awb deploy status               the journal, the release each daemon runs, locked or down since when, the
                                    egress filter's mode and counts

Three users take part and each does only its own part:

- root (this module under sudo) checks the caller, takes the lock, validates what the owner's children hand it,
  writes the journal, extracts the release, runs the scripts of the release it extracted
  (`releases/<commit>/seal/setup.sh --update`, `.../seal/web/install.sh --only`) and talks to systemd. It runs
  installed code only, never a script of the working tree, never reads the vault, never sees a passphrase and
  never opens a socket. The root path imports neither `getpass` nor `awb.vault` nor `socket`: every function that
  does is named `owner_*` and runs only in a child that dropped root for good (`_owner_main` refuses euid 0).
- the owner (SUDO_USER) plans the deploy from the repository (`awb deploy plan --json`), writes the archive of
  the target commit (`awb deploy archive COMMIT`), types the passphrase (`awb deploy unlock`) and reads the
  states (`awb deploy status --json`). These four are hidden subcommands of the installed command.
- the work user runs `awb projects sync` when the rules or the client files changed.

The unit list is the set of unit templates of the target release (seal/*.service, seal/web/*.service,
seal/web/*.socket, seal/web/*.d/*.conf); this module keeps no list of unit names. The entry module of each
installed unit comes from systemd (`systemctl show -p ExecStart,DropInPaths`), its closure from the imports of the
target tree (`ast`, module and function level, DYNAMIC for importlib). A changed file restarts the units whose
closure holds it; the fixed rules of RULES cover the files outside the package; a data file under a folder of
PACKAGE_DATA (awb/winlab/*.ps1) ships with the release and restarts nothing; a file under awb/ in no closure and
not in COMMAND_ONLY restarts every unit and prints as unmapped.

A service whose closure did not change still restarts when it runs an older release (Q-0002, `older_release_units`):
it is active, its main process started before the switch of the last deploy (the `flip` of the journal, same boot)
and the journal does not record it on the live release. Its release is neither the target nor the live one, so the
retention would prune it under the running process (the gateway of the web side, socket activated, kept a pruned
release and the host monitor saw the portal down). It restarts with the same mechanics, waits and results as any
other unit, `runs an older release` in the plan and the dry run; the build runner keeps its deferral, a timer's
oneshot its next run, the vault and the key service their own rules. A service of the web side (one a `restart` line
of seal/web/install.sh names, `web_side_units`) does not wait for the next deploy: when it is active it restarts in
this one, `runs the release before this one`, so needrestart is clean right after the deploy.

The build runner (`awb build serve`, presentations/self-build) is never started by a deploy: when it is not running
it takes the new code at its next start. While an awb-task-* unit is active its restart is deferred and root leaves
<build_root>/runs/restart-wanted; the runner exits between two tasks and systemd starts it with the new code.

Such a unit binds files of the home template read-only (automation review A1), so the plan lists the task units
(`build_busy`): while one is active (or the list fails) root passes `--no-build` to `setup.sh --update`, which
leaves the whole build side out, writes /opt/tcp-awb/BUILD-PENDING (the target) and leaves restart-wanted. A task
that starts after the plan keeps its files through the swap of the template in setup.sh. The next deploy
without a task or the runner's next start (its unit runs `setup.sh --update --pending-build` first) applies it and
removes the file; `awb deploy status` names it. `--wait-build` waits up to WAIT_BUILD_TOTAL for the task units to
end before anything changes; when they outlast it the deploy goes on as without it and exits 1.

A winlab transfer holds a deploy back (B-105): `awb winlab get` and `put` write a start (events kind `transfer`, id
MACHINE@PID) and an end. A deploy replaces the installed tree under a transfer it does not wait for (it killed a
7.86 GB get on 2026-11-25). Before the plan, root reads the events file of the board: a transfer of the last
TRANSFER_HOURS hours with no end and a live pid refuses the deploy in one line, exit 2, nothing changed, "a winlab
transfer runs for tcp-xxxx since HH:MM; deploy after it ends or with --force". `--force` goes on and says so. A start
whose pid is gone (the transfer was killed) is stale: the line says so and the deploy goes on. A host without a board
folder (a plain host) has no check, the dry run none.

Two refusals hold for every deploy (SB4), because the build runner moves `main` in <build_root>/main.git and a copy
that is behind would revert its work and restart both daemons: a deployed commit (the release `src` points at, read
with the journal) that is no commit of the repository, and a target that does not descend from it unless `--to` or
`--rollback` names it. Both name `git pull --rebase <build_root>/main.git main`. `--task ID` fetches `main` of
main.git into the owner's copy and fast-forwards it (a dry run fetches only), refused while his tree has changes,
his copy is not on `main` or his `main` has commits main.git lacks; the target is the commit the runner recorded
as green in runs/<ID>/<n>/commit, which must be on that `main`. The run records are read here without importing
awb.build, so a change of the runner's module restarts no unit that imports this one.

The gate (threat model G2): before a release is installed the owner's plan child runs the commit gate over the
commits from the deployed release to the target, the whole history when no release is deployed. The deploy is
inside: it runs no content check (B-087, the owner's word of 2026-11-25), no name, secret, path or id is looked for
and no register is needed; the names and secrets are checked where the commits leave, at the push. What stays is a
co-author line that names an assistant in a message and a text over the size limit. One finding refuses the plan
with the commit and the class and never a value, so root installs nothing; a gate that cannot run (git failed)
refuses too. The verdict is a note of the plan (`# gate: ...`), so the dry run shows it.

The page step (B-046) comes after the units: the console page of the release (PAGE) goes live when its bytes differ
from the live page of the web folder (publish.SRV), through the checks as the owner and the backup of
`awb web publish FILE` (`publish.release_page`). It prints one line, page published (backup NAME), page unchanged,
page refused (REASON, the live page stays) or page skipped on a host without the web folder; a refusal never fails
the deploy. The dry run prints what the step would do.

The journal /opt/tcp-awb/DEPLOYED (root, 644) is written `running` before anything changes, updated after every
step and marked `done` at the end; a run that dies leaves its units pending for the next one.

Exit codes: 0 done and nothing pending, 1 a step failed or a unit is pending, 2 refused before anything changed.
"""
from __future__ import annotations

import ast
import datetime as dt
import fcntl
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from awb import config
from awb import events  # Q-0014: the line above stays as it is, a test of the root path plants an import into it

OPT = Path("/opt/tcp-awb")
BIN = "/usr/local/bin/awb"
# the secure_path of sudo on this host: the children of root and of the drop get it, never the caller's PATH
SECURE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin"
LOCK_NAME = "awb-deploy.lock"
JOURNAL_NAME = "DEPLOYED"
LOG_NAME = "deploy.log"
PRE_DEPLOY = "pre-deploy"
COMMIT_RE = re.compile(r"^[0-9a-f]{40}\Z")   # \Z: a "$" would let a trailing newline through
UNIT_RE = re.compile(r"^awb-[a-z0-9-]+\.(service|socket)\Z")
TASK_UNIT_RE = re.compile(r"^awb-task-[A-Za-z0-9-]{1,40}\.service\Z")
RESTART_WANTED = "restart-wanted"   # in <build_root>/runs: the build runner exits between two tasks
RUNNER_STATE = "runner.state"       # in <build_root>/runs: `pid release idle|busy since` of the serving runner
RUNNER_GRACE = 120.0                # an idle runner on an older release past this long after the flip fails the status
BUILD_PENDING = "BUILD-PENDING"     # in the install root: the build side a deploy left out (seal/setup.sh reads it)
WAIT_BUILD_TOTAL = 3600.0           # --wait-build waits this long at most for the task units to end
WAIT_BUILD_POLL = 10.0
TRANSFER_HOURS = 24                 # a winlab transfer that started this long ago or less and has no end holds a deploy
RUNNING_STATES = ("active", "activating", "reloading")
SINCE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
ALIAS_RE = re.compile(r"^[\w.-]{1,40}\Z")
PROBE_RE = re.compile(r"^/run/[A-Za-z0-9._/-]+\Z")
ACTIONS = ("restart", "reload", "unchanged", "not installed")
KINDS = ("vault", "keys", "service", "web")
STATES = ("unlocked", "locked", "plain", "down", "unknown")
RESULTS = ("pending", "restarted", "reloaded", "unchanged", "failed", "not installed")
WAIT_TOTAL = 20.0       # a restarted unit must be active within this many seconds
WAIT_HOLD = 3.0         # and keep its MainPID this long
FINAL_AFTER = 5.0       # the last read of NRestarts and ActiveState comes at least this long after the restarts
UNLOCK_TRIES = 3
PROBE_PATH = "/.awb-deploy-probe"   # a path no API of the web side acts on
PAGE = "awb/tcp/web/portal.html"     # the console page of a release, published by the page step (B-046)

# The two daemons that hold secrets are found by their command, not by a unit name: (command, subcommand) of the
# ExecStart of a seal/*.service template. Each runs one module of cli.DELEGATED; the hand-over (T2) is read from it.
DAEMON_COMMANDS = {("vault", "serve"): "vault", ("keys", "serve"): "keys"}
DAEMON_ORDER = ("vault", "keys")

# The entry modules that read the rules at their start: the units that start them restart when rules/** changed.
RULES_ENTRIES = frozenset({"awb/tcp/ask.py", "awb/tcp/web/chat_service.py"})
# The modules that read a file of rules/ when they are imported (awb/patterns.py: ALLOW_DOMAINS): a unit whose
# closure holds one of them runs the old rules until it is reloaded or restarted, so a change of rules/** counts as
# a change for it, a vault daemon included (it reloads, kept unlocked).
RULES_IMPORTERS = frozenset({"awb/patterns.py"})

# importlib calls the import map cannot follow, keyed by file and the function that holds the call. SUBCOMMAND:
# the dispatcher of cli.py runs the module of the command it was given, which is resolved per unit from its
# ExecStart (`awb vault serve` runs awb/vault.py), not added to every unit.
SUBCOMMAND = "subcommand"
DYNAMIC: dict[tuple[str, str], object] = {
    ("awb/cli.py", "_delegate"): SUBCOMMAND,
    ("awb/cli.py", "_exchange_leftovers"): ("awb.tcp.xchg",),
    ("awb/cli.py", "_cmd_close"): ("awb.tcp.bucketgrant",),
    ("awb/cli.py", "status_lines"): ("awb.tcp.keys",),
    ("awb/cli.py", "preflight_checks"): ("awb.tcp.tenanttags",),
    ("awb/career.py", "_writing_module"): ("awb.writing",),
    ("awb/review.py", "_writing_tells"): ("awb.writing",),
    ("awb/extract/__init__.py", "_call_reader"): ("awb.extract.archive", "awb.extract.mail", "awb.extract.office",
                                                  "awb.extract.pdf", "awb.extract.text"),
    ("awb/hooks.py", "_module"): ("awb.check", "awb.gate", "awb.writing", "awb.review", "awb.kb", "awb.career",
                                  "awb.tcp.docsreview"),
    ("awb/deploy.py", "owner_keys"): ("awb.tcp.keys",),
    ("awb/projects.py", "mail_owner_commands"): ("awb.tcp.keys",),
    ("awb/importcmd.py", "_send_mail"): ("awb.tcp.keys",),
    ("awb/translate.py", "_ask_module"): ("awb.tcp.ask",),
    # awb report --codes is a command and two hourly oneshots (awb-report-codes and -work): no daemon reaches it
    ("awb/ledger.py", "_codes_module"): (),
    # awb voice learn DRAFT - is the owner's command: it loads the paste door of the intake by name and no unit runs it
    ("awb/writing.py", "learn_owner"): (),
    # awb check learn and awb check allow are the owner's commands (the nightly timer runs a oneshot): the check loads
    # their module by name and no daemon reaches it
    ("awb/check.py", "_learning_command"): (),
    # awb winlab run|start|status|log|stop|put|get run in a project session: the registry loads them by name, so the
    # owner status, which imports the registry, keeps out of the paste rules
    ("awb/winlab.py", "_session_module"): (),
    # awb files plan reads the keys of the lab bucket and INDEX.md through the platform package, loaded by name
    ("awb/filesplan.py", "_platform"): ("awb.tcp.keys", "awb.tcp.keys_exchange", "awb.tcp.xchg"),
    # tools/bucket_src_archive.py reads the put rules of the lab bucket through the platform package, loaded by name
    ("awb/srcmove.py", "_kx"): ("awb.tcp.keys_exchange",),
    # tools/bucket_input_backfill.py puts the input copies through the key service's code, loaded by name
    ("awb/inputfill.py", "_kx"): ("awb.tcp.keys_exchange",),
    # awb price pool loads the pooled Reserved arithmetic by name: the units that import awb/tcp/price.py never reach
    # it (B-044)
    ("awb/tcp/price.py", "_pool_module"): (),
    # awb price, awb pricebook and awb migrate read the announced prices of the service description by name: no unit
    # that imports awb/tcp/price.py needs them
    ("awb/tcp/price.py", "contract"): (),
    # awb wipe-learn show is the owner's command: it reads originals through the intake readers, loaded by name so
    # that the owner status, which imports awb/wipelearn.py, never reaches them; the materials service imports the
    # module itself for the wipe review of the owner console (awb/tcp/web/wipe_review.py)
    ("awb/wipelearn.py", "_show_module"): (),
    # awb tenant cost and awb tenant snapshot load the cost estimate by name: the tenant inventory of the console,
    # which imports awb/tcp/tenants.py, never reaches it (B-048)
    ("awb/tcp/tenants.py", "_cost_module"): (),
    # awb tenant billed loads the billed cost puller by name (command only)
    ("awb/tcp/tenants.py", "_billed_module"): (),
    # the owner status reads the redo list of awb import by name (console gap 8): its minute timer is a oneshot,
    # no daemon reaches the import command
    ("awb/tcp/ownerextra.py", "_import_module"): (),
    # awb winlab serve is the lab broker (task WL part 4), the unit of seal/awb-winlab.service
    ("awb/winlab.py", "_broker_module"): ("awb.tcp.winbroker",),
}

# Modules no unit imports: they run as a command and in no daemon, so a change of one restarts nothing.
COMMAND_ONLY: dict[str, str] = {
    "awb/seal.py": "awb seal check, run by the work user against the host",
    "awb/state.py": "awb state rotate, run in a working session on its own STATE.md",
    "awb/prtake.py": "awb pr take, run by the owner in his own working copy",
    "awb/ctxprofile.py": "awb context profile, run by the owner or a side session on demand; no service imports it",
    "awb/kbbench.py": "awb kb bench run|compare, run by the owner or a session on demand; the budget reads the runs through awb/benchruns.py",
    "awb/material.py": "awb material add, run in a working session with the pasted text on standard input",
    "awb/paste.py": "awb paste, run in a working session with a terminal output on standard input",
    "awb/importcmd.py": "awb import, run by the owner in his own terminal",
    "awb/importauto.py": "awb import --auto, run by the owner's timer awb-import-auto (a oneshot, new code each run)",
    "awb/dryfailed.py": "awb import --dry-failed and dry-report, run by the owner's timer awb-import-auto or a terminal",
    "awb/redoauto.py": "the redo of a copy after an intake fix, run by the owner's timer awb-import-auto",
    "awb/importdupes.py": "the content hashes of awb import (repeated files), run with awb import and its timer",
    "awb/cleanfetch.py": "awb clean fetch, run on the owner's laptop",
    "awb/relayout.py": "tools/bucket_relayout.py, the one move of both buckets to one layout, run by hand on the host",
    "awb/srcmove.py": "tools/bucket_src_archive.py, the one move of the lab bucket into src/ and _archive/, run by hand on the host",
    "awb/inputfill.py": "tools/bucket_input_backfill.py, the one backfill of input/ of the lab bucket, run by hand on the host",
    "awb/cleanserve.py": "awb clean serve, the local page of the owner's laptop",
    "awb/cleanreport.py": "awb clean report, run on the owner's laptop",
    "awb/reportbook.py": "the fingerprint of the report workbook, read by awb clean on the laptop and awb import",
    "awb/cleaninventory.py": "awb clean inventory, run on the owner's laptop",
    "awb/cleanfiles.py": "awb clean files plan|apply|undo, run on the owner's laptop (task R6)",
    "awb/clean.py": "awb clean, run on the owner's laptop (and awb import --auto reads its name rule)",
    "awb/cleanupdate.py": "awb clean update --boot|--quiet, apt-hook and the version line, run on the owner's laptop",
    "awb/cleanlm.py": "awb clean --llm, teach and measure, run on the owner's laptop (B-051)",
    "awb/fplearn_cmd.py": "awb check learn and awb check allow, run by the owner's timer and in his own terminal",
    "awb/reportcompare.py": "awb compare, two import reports side by side, run by the owner or a session",
    "awb/pastein.py": "awb import --paste, run by the owner in his own terminal",
    "awb/wipe.py": "the old import path of awb/intake/wipe/ (F1 step 8), which no module of a unit imports",
    "awb/tcp/labwrites.py": "awb keys lab-writes --from-recipes, started by the owner's command as a child process",
    "awb/tcp/inbox.py": "awb inbox take, run in a working session",
    "awb/tcp/awb_mcp.py": "awb mcp serve, started by an MCP client of a working session on stdio and ended with it",
    "awb/exitpack.py": "awb exit pack, run by the owner in his own terminal or by his weekly user timer",
    "awb/tcp/codex.py": "awb codex usage|run|status, run by the steering session; the codex CLI is a child process",
    "awb/tcp/fetch.py": "awb fetch, run by the owner in his own terminal",
    "awb/start.py": "awb start, run by the owner in his own terminal",
    "awb/tcp/migrate.py": "awb migrate, run in a working session",
    "awb/tcp/rvtools.py": "the VMware inventory of awb migrate, run in a working session",
    "awb/tcp/licences.py": "awb migrate licences, run in a working session",
    "awb/tcp/billed.py": "awb tenant billed and awb cost billed, run by the owner side and in working sessions",
    "awb/tcp/lab.py": "awb lab list|dry-run|run, run in a working session",
    "awb/labwait.py": "awb lab console NAME --until TEXT, run in a working session",
    "awb/tcp/migrateveeam.py": "awb lab migrate-veeam plan|check, run in a working session (tcp-bytg 2026-11-30-9)",
    "awb/winlabsession.py": "awb winlab run|start|status|log|stop|put|get, run in a project session (task WL part 3)",
    "awb/tcp/solutions.py": ("awb solutions build|status|screen|release|sweep, run in the solutions project or as "
                             "the work user, and the refresh part packages (Q-0019)"),
    "awb/tcp/recheck.py": "awb kb recheck-run, run in a working session or by the steering session",
    "awb/tcp/recheckwatch.py": "awb kb recheck-watch, run by the owner's timer awb-kb-recheck-watch every 15 minutes",
    "awb/tcp/platformstatus.py": ("awb platform-status pull|show, run in a working session or by the work user's "
                                  "oneshot every 15 minutes (new code each run)"),
    "awb/tcp/refresh.py": "awb refresh, run by the owner or a timer of his",
    "awb/reportcodes.py": ("awb report --codes, run by the owner, his hourly timer awb-report-codes and the work "
                           "side's awb-report-codes-work (oneshots)"),
    "awb/reportkpi.py": ("the KPI file beside projects.csv of awb report --codes (task 7), loaded by it only, so the "
                         "same oneshots"),
    "awb/tcp/dataset.py": "awb dataset build|put|weekly, run by the owner, the refresh or his timer awb-dataset-weekly",
    "awb/tcp/tcp_facts_mcp.py": "the MCP server of the dataset, copied into every build and run by its recipient",
    "awb/tcp/flavorcapture.py": ("awb dataset flavors, the capture of the ECS and RDS flavor lists through the key "
                                 "service, run by the owner, his timer awb-dataset-weekly or a working session"),
    "awb/tcp/factsmapping.py": ("the AWS and Azure service mapping of the dataset, built inside awb dataset build "
                                "(loaded by awb/tcp/dataset.py only, so the same owner runs and timer)"),
    "awb/tcp/web/contract.py": "awb api write|check, writes and checks docs/api/openapi.yaml",
    "awb/tcp/ui.py": "awb ui submit|status|watch, run by the owner; a watch runs as his own background process",
    "awb/tcp/pricebook.py": "awb pricebook build|diff, run in a working session or by the owner",
    "awb/tcp/pricepool.py": ("the pooled Reserved arithmetic of awb price pool (loaded by name) and of awb pricebook "
                             "mode: pool, run in a working session or by the owner (B-044)"),
    "awb/tcp/pricecontract.py": ("the announced prices of the service description for awb price, awb pricebook and "
                                 "awb migrate estimate (loaded by name), run in a working session or by the owner"),
    "awb/tcp/tenantcost.py": ("the monthly cost estimate of awb tenant cost and awb tenant snapshot (loaded by name), "
                              "run by the owner (B-048)"),
    "awb/tcp/howto.py": "awb howto draft|render, run in a working session or by the owner",
    "awb/pdf.py": ("awb pdf, run in a working session or by the owner; the writer of awb howto render --pdf and of "
                   "HOW-TO.pdf"),
    "awb/pdffont.py": "the embedded fonts of awb pdf (text outside WinAnsi), which is command only",
    "awb/pdffig.py": "the figures of awb pdf (PNG, JPEG and inline SVG), which is command only",
    "awb/docx.py": "awb docx, run in a working session or by the owner (a Word file of a deliverable)",
    "awb/version.py": "awb version live, run in a working session or by the owner against the deploy journal",
    "awb/confusables.py": "python -m awb.confusables, run once by a build session to write awb/confusables_latin.py",
}

# Folders of the package that hold data and no module and the data files no unit reads: the release ships them (the
# archive is the whole commit) and a command reads them, no unit, so a change of one restarts nothing.
PACKAGE_DATA: dict[str, str] = {
    "awb/winlab/": "setup.ps1 and remove.ps1, printed by the owner's awb winlab bootstrap and awb winlab remove",
    "awb/tcp/web/fonts/": "the licence of the page's font; the font itself lives beside the live page (config.WEB_PAGE_DIR / fonts), the gateway checks its hash",
    PAGE: "the console page: the page step of the deploy publishes it, the gateway reads only the published copy",
}

# Files outside the package, first match wins. A value is a tuple of effects: "all" (every unit), "rules" (the
# units of RULES_ENTRIES), "sync" (awb projects sync as the work user) or nothing at all.
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("rules/", ("rules", "sync")),
    ("seal/work-claude/", ("sync",)),
    ("seal/setup.sh", ()),
    ("seal/verify.sh", ()),
    ("seal/workpath.py", ()),
    ("seal/needrestart-awb.conf", ()),
    ("seal/egress/", ()),
    ("seal/awb-egress.timer", ()),
    ("seal/awb-host-watch.timer", ()),
    ("seal/awb-anon-crosscheck.timer", ()),
    ("seal/build-claude/", ()),
    ("hooks-build/", ()),
    ("seal/web/install.sh", ()),
    ("seal/README.md", ()),
    ("seal/web/README.md", ()),
    ("pyproject.toml", ("all",)),
    ("tests/", ()),
    ("docs/", ()),
    ("build/", ()),
    ("plugin/", ()),
    (".claude-plugin/", ()),
    ("presentations/", ()),
    ("calibration/", ()),
    ("workflows/", ()),
    ("recipes/", ()),
    ("hooks/", ()),
    ("LICENSE", ()),
    ("NOTICE", ()),
    (".gitignore", ()),
)
SYNC_FILES = frozenset({"awb/rulesync.py"})


class Refused(Exception):
    """Exit 2: refused before anything changed. The message carries no value of the caller."""


class StepFailed(Exception):
    """Exit 1: a step failed after the journal was written."""


# --------------------------------------------------------------------------- the host, injectable for the tests


@dataclass
class Host:
    root: Path = OPT
    etc: Path = Path("/etc")
    run_dir: Path = Path("/run")
    runner: Callable = subprocess.run
    geteuid: Callable = os.geteuid
    environ: dict = field(default_factory=lambda: dict(os.environ))
    module_file: Path = Path(__file__)
    getpwnam: Callable = pwd.getpwnam
    getgrouplist: Callable = os.getgrouplist
    clock: Callable = time.monotonic
    sleep: Callable = time.sleep
    cwd: Path | None = None
    bin: str = BIN
    daemons: Callable | None = None      # owner side: the states of the two daemons (tests give a stand-in)
    build_root: Path | None = None       # None: config.build_root() (the self-build's folder)
    gate: Callable | None = None         # owner side: the gate over deployed..target, None: owner_gate (tests give
    #                                      a stand-in)
    web_root: Path | None = None         # the folder of the live page, None: publish.SRV (tests give a temp folder)
    chown: Callable = os.chown
    pid_alive: Callable | None = None    # a process id lives: None is pid_alive() (tests give a stand-in)
    wall: Callable | None = None         # the wall clock as an aware datetime, None: now in UTC (tests give a time)

    @property
    def units_dir(self) -> Path:
        return self.etc / "systemd" / "system"

    @property
    def journal(self) -> Path:
        return self.root / JOURNAL_NAME

    @property
    def releases(self) -> Path:
        return self.root / "releases"


def say(line: str) -> None:
    print(line, flush=True)


def cmdline(cmd) -> str:
    return " ".join(shlex.quote(str(a)) for a in cmd)


def short(commit: str | None) -> str:
    if not commit:
        return "none"
    return commit[:7] if COMMIT_RE.match(commit) else commit


# --------------------------------------------------------------------------- trees: the files of one commit


class DirTree:
    """The files of a folder (a release, a copy of the repository in a test)."""

    SKIP_DIRS = ("__pycache__", ".git")
    """Names the walk never enters or lists, at any depth (`.git` is a file in a worktree)."""
    SKIP_AT_ROOT = (".claude/worktrees",)
    """Folders of the root the walk never enters: the working copies of side sessions inside a working copy, each a
    whole repository again (about 100 of them with 87 000 files made a test of the deploy time out on 2026-12-05).
    A release and an export hold no such folder, so what a release tree holds does not change."""

    def __init__(self, root: Path):
        self.root = Path(root)
        if any(part in self.SKIP_DIRS for part in self.root.parts):
            self._files = []            # as before: a root inside such a folder holds nothing
            return
        files = []
        for here, dirs, names in os.walk(self.root):
            rel = Path(here).relative_to(self.root)
            dirs[:] = [d for d in dirs if d not in self.SKIP_DIRS
                       and (rel / d).as_posix() not in self.SKIP_AT_ROOT]
            files += [(rel / n).as_posix() for n in names if n not in self.SKIP_DIRS and (Path(here) / n).is_file()]
        self._files = sorted(files)

    def files(self) -> list[str]:
        return list(self._files)

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")


class GitTree:
    """The files of one commit, read with git as the user who runs it (the owner)."""

    def __init__(self, repo: Path, commit: str, runner: Callable):
        self.repo, self.commit, self.runner = Path(repo), commit, runner
        out = git(runner, repo, "ls-tree", "-r", "-z", "--name-only", commit)
        self._files = sorted(x for x in out.split("\0") if x)
        self._cache: dict[str, str] = {}

    def files(self) -> list[str]:
        return list(self._files)

    def preload(self, rels: list[str]) -> None:
        want = [r for r in rels if r not in self._cache]
        if not want:
            return
        res = self.runner(["git", "-C", str(self.repo), "cat-file", "--batch"], capture_output=True,
                          input="".join("%s:%s\n" % (self.commit, r) for r in want).encode("utf-8"))
        if res.returncode != 0:
            raise Refused("git cat-file failed in the repository")
        data, pos = res.stdout, 0
        for rel in want:
            nl = data.index(b"\n", pos)
            head = data[pos:nl].decode("ascii", "replace").split()
            pos = nl + 1
            if len(head) < 3 or head[1] != "blob":
                self._cache[rel] = ""
                continue
            size = int(head[2])
            self._cache[rel] = data[pos:pos + size].decode("utf-8", "replace")
            pos += size + 1

    def read(self, rel: str) -> str:
        if rel not in self._cache:
            self.preload([rel])
        return self._cache[rel]


def git(runner: Callable, repo: Path, *args: str) -> str:
    res = runner(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise Refused("git %s failed in the repository" % args[0])
    return res.stdout


# --------------------------------------------------------------------------- the unit templates


def templates(tree) -> dict[str, dict]:
    """{unit: {"kind": "service" or "web", "files": [template paths], "dropins": [drop-in paths]}} from the
    template files of a tree. The single source of the unit list."""
    out: dict[str, dict] = {}

    def entry(unit: str, kind: str) -> dict:
        return out.setdefault(unit, {"kind": kind, "files": [], "dropins": []})

    for rel in tree.files():
        parts = rel.split("/")
        if len(parts) == 2 and parts[0] == "seal" and parts[1].endswith(".service"):
            entry(parts[1], "service")["files"].append(rel)
        elif len(parts) == 3 and parts[:2] == ["seal", "web"] and parts[2].endswith((".service", ".socket")):
            entry(parts[2], "web")["files"].append(rel)
    for rel in tree.files():
        parts = rel.split("/")
        if len(parts) == 4 and parts[:2] == ["seal", "web"] and parts[2].endswith(".d") and parts[3].endswith(".conf"):
            unit = parts[2][:-2]
            entry(unit, "web" if unit not in out else out[unit]["kind"])["dropins"].append(rel)
    for info in out.values():
        info["files"].sort()
        info["dropins"].sort()
    return dict(sorted(out.items()))


def template_of(rel: str, units: dict[str, dict]) -> str | None:
    """The unit whose template or drop-in `rel` is."""
    for unit, info in units.items():
        if rel in info["files"] or rel in info["dropins"]:
            return unit
    return None


def exec_start(text: str, base: list[str] | None = None) -> list[str] | None:
    """The last ExecStart of a unit file or drop-in; an empty `ExecStart=` clears the one of `base`."""
    argv = base
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("ExecStart="):
            value = line[len("ExecStart="):].strip()
            argv = shlex.split(value) if value else None
    return argv


def socket_service(tree, units: dict[str, dict], unit: str) -> str:
    """The service a socket unit starts: its template's Service= line, else the unit of the same name."""
    for rel in units.get(unit, {}).get("files", []):
        m = re.search(r"^Service=(\S+)\s*$", tree.read(rel), re.M)
        if m:
            return m.group(1)
    return unit[:-len(".socket")] + ".service"


def oneshot_units(tree, units: dict[str, dict]) -> set[str]:
    """The services of Type=oneshot (a timer starts them): a deploy never restarts one, which would wait for it to
    stay active; the next run of the timer takes the new code."""
    return {unit for unit, info in units.items() if unit.endswith(".service") and any(
        re.search(r"^Type=oneshot\s*$", tree.read(rel), re.M) for rel in info["files"] + info["dropins"])}


def held_sockets(tree, units: dict[str, dict]) -> set[str]:
    """The socket units a service template names in its Sockets= line: the service is started on its own and keeps
    the listening sockets when it restarts, so a code change restarts the service and never the socket."""
    out = set()
    for unit, info in units.items():
        if unit.endswith(".service"):
            for rel in info["files"] + info["dropins"]:
                for m in re.finditer(r"^Sockets=(.+)$", tree.read(rel), re.M):
                    out |= {s for s in m.group(1).split() if s in units}
    return out


def template_entries(tree, units: dict[str, dict]) -> dict[str, list[str] | None]:
    """{unit: argv} from the templates and their drop-ins (the map a host gets once install.sh ran)."""
    out = {}
    for unit, info in units.items():
        argv = None
        for rel in info["files"] + info["dropins"]:
            argv = exec_start(tree.read(rel), argv)
        out[unit] = argv
    return out


# --------------------------------------------------------------------------- systemd, read only


SHOW_PROPS = ("Id", "LoadState", "ActiveState", "SubState", "MainPID", "ExecMainStartTimestampMonotonic", "CanReload",
              "ExecStart", "DropInPaths", "InactiveEnterTimestamp", "NRestarts", "Listen", "FragmentPath")


def systemd_show(runner: Callable, units: list[str], props=SHOW_PROPS) -> dict[str, dict]:
    """{unit: {property: value}} from one `systemctl show`. A unit systemd does not know has LoadState not-found."""
    if not units:
        return {}
    res = runner(["systemctl", "show", "-p", ",".join(props), "--", *units], capture_output=True, text=True)
    out: dict[str, dict] = {}
    if res.returncode != 0:
        return {u: {"LoadState": "unknown"} for u in units}
    blocks = [b for b in res.stdout.split("\n\n") if b.strip()]
    for i, block in enumerate(blocks):
        info: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition("=")
            info.setdefault(key, value)
        unit = info.get("Id") or (units[i] if i < len(units) else None)
        if unit:
            out[unit] = info
    for u in units:
        out.setdefault(u, {"LoadState": "unknown"})
    return out


def installed_argv(info: dict) -> list[str] | None:
    """The argv of the last ExecStart systemd shows for an installed unit."""
    found = re.findall(r"argv\[\]=(.*?) ; ignore_errors=", info.get("ExecStart", ""))
    return found[-1].split() if found else None


def is_installed(info: dict) -> bool:
    return info.get("LoadState") == "loaded"


# --------------------------------------------------------------------------- the import map


def _module_file(name: str, files: set[str]) -> str | None:
    p = name.replace(".", "/")
    if p + ".py" in files:
        return p + ".py"
    if p + "/__init__.py" in files:
        return p + "/__init__.py"
    return None


def _with_parents(name: str, files: set[str]) -> set[str]:
    """The file of a module and of every package above it (importing awb.tcp.keys runs awb/tcp/__init__.py)."""
    out = set()
    parts = name.split(".")
    for i in range(1, len(parts) + 1):
        f = _module_file(".".join(parts[:i]), files)
        if f:
            out.add(f)
    return out


def _package(rel: str) -> str:
    mod = rel[:-3].replace("/", ".")
    return mod[:-len(".__init__")] if mod.endswith(".__init__") else mod.rsplit(".", 1)[0]


def _enclosing(tree: ast.AST) -> dict[ast.AST, str]:
    """Each node to the name of the outermost function that holds it ("" at module level)."""
    owner: dict[ast.AST, str] = {}

    def walk(node, name):
        for child in ast.iter_child_nodes(node):
            n = name
            if not name and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = child.name
            owner[child] = n
            walk(child, n)

    walk(tree, "")
    return owner


def _is_dynamic_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
    if name not in ("import_module", "__import__"):
        return False
    arg = node.args[0] if node.args else None
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and not arg.value.startswith("awb"):
        return False        # the standard library by a constant name
    return True


def parse_imports(rel: str, text: str, files: set[str]) -> tuple[set[str], list[str]]:
    """(the files of the package `rel` imports at any level, the functions that call importlib with a name the
    map cannot read)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set(), ["<syntax error>"]
    pkg = _package(rel)
    out: set[str] = set()
    sites: list[str] = []
    owner = _enclosing(tree)
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".")
                parts = parts[:len(parts) - (node.level - 1)] if node.level > 1 else parts
                base = ".".join(parts + ([node.module] if node.module else []))
            names = [base] + ["%s.%s" % (base, a.name) for a in node.names]
        elif _is_dynamic_call(node):
            sites.append(owner.get(node, ""))
        for name in names:
            if name == "awb" or name.startswith("awb."):
                out |= _with_parents(name, files)
    out.discard(rel)
    return out, sites


@dataclass
class ImportMap:
    files: set[str]
    edges: dict[str, set[str]]
    sites: dict[str, list[str]]       # file -> functions with an importlib call
    delegated: dict[str, str]         # command -> module of cli.DELEGATED

    def closure(self, entries: set[str]) -> set[str]:
        seen: set[str] = set()
        todo = list(entries)
        while todo:
            f = todo.pop()
            if f in seen or f not in self.files:
                continue
            seen.add(f)
            todo.extend(self.edges.get(f, ()))
        return seen

    def unlisted_dynamic(self) -> list[str]:
        """'file:function' of every importlib call that DYNAMIC does not name."""
        return sorted("%s:%s" % (f, fn) for f, fns in self.sites.items() for fn in fns if (f, fn) not in DYNAMIC)


def delegated_of(text: str) -> dict[str, str]:
    """cli.DELEGATED of a tree, read with ast: {command: module}."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DELEGATED" for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                return {}
            return {k: v[0] for k, v in value.items() if isinstance(v, tuple) and v}
    return {}


def import_map(tree) -> ImportMap:
    rels = [r for r in tree.files() if r.startswith("awb/") and r.endswith(".py")]
    if hasattr(tree, "preload"):
        tree.preload(rels)
    files = set(rels)
    edges, sites = {}, {}
    for rel in rels:
        edges[rel], found = parse_imports(rel, tree.read(rel), files)
        if found:
            sites[rel] = found
    for (rel, _fn), targets in DYNAMIC.items():
        if rel in files and targets != SUBCOMMAND:
            for name in targets:
                edges[rel] |= _with_parents(name, files)
    delegated = delegated_of(tree.read("awb/cli.py")) if "awb/cli.py" in files else {}
    return ImportMap(files, edges, sites, delegated)


def entry_files(argv: list[str] | None, imap: ImportMap, root: Path = OPT) -> set[str] | None:
    """The files a unit starts from, from its ExecStart: `awb SUB ...` (the installed command or `-m awb`), `-m
    awb.x.y` or a script under <root>/src. None when the entry cannot be read (every change restarts the unit)."""
    if not argv:
        return None
    files = imap.files
    module, rest = None, []
    if "-m" in argv:
        i = argv.index("-m")
        if i + 1 < len(argv):
            module, rest = argv[i + 1], argv[i + 2:]
    elif os.path.basename(argv[0]) == "awb":
        module, rest = "awb", argv[1:]
    else:
        for a in argv[1:]:
            for prefix in ("%s/src/" % root, "%s/releases/" % root):
                if a.startswith(prefix) and a.endswith(".py"):
                    rel = a[len(prefix):]
                    if prefix.endswith("releases/"):
                        rel = rel.split("/", 1)[1] if "/" in rel else rel
                    if rel in files:
                        return {rel}
        return None
    if module == "awb":
        out = {f for f in ("awb/__init__.py", "awb/__main__.py", "awb/cli.py") if f in files}
        sub = next((a for a in rest if not a.startswith("-")), None)
        if sub in imap.delegated:
            out |= _with_parents("awb." + imap.delegated[sub], files)
        return out
    found = _with_parents(module, files)
    main = module.replace(".", "/") + "/__main__.py"
    if main in files:
        found.add(main)
    return found or None


def daemon_kind(argv: list[str] | None) -> str | None:
    """vault or keys when the argv starts one of the two daemons."""
    if not argv:
        return None
    if "-m" in argv:
        i = argv.index("-m")
        if i + 1 >= len(argv) or argv[i + 1] != "awb":
            return None
        rest = argv[i + 2:]
    elif os.path.basename(argv[0]) == "awb":
        rest = argv[1:]
    else:
        return None
    words = [a for a in rest if not a.startswith("-")][:2]
    return DAEMON_COMMANDS.get(tuple(words)) if len(words) == 2 else None


def is_build_runner(argv: list[str] | None) -> bool:
    """True when the argv starts the build runner, `awb build serve` (the installed command or `-m awb`)."""
    if not argv:
        return False
    if "-m" in argv:
        i = argv.index("-m")
        if i + 1 >= len(argv) or argv[i + 1] != "awb":
            return False
        rest = argv[i + 2:]
    elif os.path.basename(argv[0]) == "awb":
        rest = argv[1:]
    else:
        return False
    return [a for a in rest if not a.startswith("-")][:2] == ["build", "serve"]


def active_task_units(runner: Callable) -> list[str] | None:
    """The active task units of the build runner (awb-task-*.service), None when systemd could not list them."""
    res = runner(["systemctl", "list-units", "--plain", "--no-legend", "--state=active", "--type=service", "--",
                  "awb-task-*"], capture_output=True, text=True)
    if res.returncode != 0:
        return None
    names = [line.split()[0] for line in (res.stdout or "").splitlines() if line.split()]
    return sorted(n for n in names if TASK_UNIT_RE.match(n))


def build_runner_action(show: dict, runner: Callable, reason: str) -> tuple[str, str, bool]:
    """(action, reason, restart wanted) for a build runner a deploy would restart. A runner that is not running is
    left alone: it takes the new code when it starts (its unit waits for SB3, `awb build stop` keeps it down). While a
    task unit is active, or when the task units cannot be listed, the restart is deferred: root leaves restart-wanted
    and the runner exits between two tasks (presentations/self-build, DESIGN.md section 3)."""
    if show.get("ActiveState") not in RUNNING_STATES:
        return "unchanged", "the build runner is not running; it starts with the new code", False
    tasks = active_task_units(runner)
    if tasks is None:
        return "unchanged", "deferred: the task units could not be listed; the runner exits between tasks", True
    if tasks:
        return "unchanged", "deferred: %s runs; the runner exits between tasks" % tasks[0], True
    return "restart", reason, False


def install_sh_units(text: str) -> set[str]:
    """Every unit a `restart VERB UNIT...` line of seal/web/install.sh names: the units `install.sh --only` restarts."""
    out = set()
    for line in text.splitlines():
        if line.startswith("restart "):
            out |= {w for w in line.split() if UNIT_RE.match(w)}
    return out


def split_services(web_live: bool, services: list[dict], web: list[dict],
                   named: set[str] | list[str] | None) -> tuple[list[dict], list[dict]]:
    """(the units for `install.sh --only`, the units for `systemctl restart`). With the web side live install.sh
    restarts the web units and the services it names; it skips any other unit it is given, so a service it does not
    name (the build runner, the egress filter) goes to systemctl (2026-10-20: awb-buildd ran six days through about
    thirty deploys that marked it restarted). `named` None (a plan of before this rule) keeps the old split."""
    if not web_live:
        return [], services
    if named is None:
        return services + web, []
    named = set(named)
    return [u for u in services if u["unit"] in named] + web, [u for u in services if u["unit"] not in named]


def runner_state_path(host: "Host") -> Path:
    return restart_wanted_path(host).parent / RUNNER_STATE


def read_runner_state(path: Path) -> dict | None:
    """The record of the serving build runner (awb/buildrun.py Runner.record): pid, release, idle or busy, since.
    None when there is none or it does not parse."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        text = os.read(fd, 4096).decode("ascii", "replace")
    except OSError:
        return None
    finally:
        os.close(fd)
    parts = text.strip().split("\t")
    if len(parts) != 4 or not parts[0].isdigit() or parts[2] not in ("idle", "busy"):
        return None
    release = parts[1] if COMMIT_RE.match(parts[1]) else None
    return {"pid": int(parts[0]), "release": release, "state": parts[2], "since": parts[3]}


def runner_alive(pid: int) -> bool:
    """The pid runs `awb build serve` (its command line read from /proc, so a reused pid does not count)."""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as fh:
            argv = fh.read().split(b"\0")
    except OSError:
        return False
    return is_build_runner([a.decode("utf-8", "replace") for a in argv if a])


def build_runner_line(record: dict | None, live: str | None, flipped: float | None, now: float,
                      alive: Callable[[int], bool] = runner_alive) -> tuple[str, bool]:
    """(the status line of the build runner, True when it fails): an idle runner whose release is not the live one
    RUNNER_GRACE after the flip has missed its restart. A busy runner exits after its step; one that is not running
    starts with the live release."""
    if record is None:
        return "build runner: no record (not running or started before %s)" % RUNNER_STATE, False
    if not alive(record["pid"]):
        return "build runner: not running; it starts with release %s" % short(live), False
    release = record["release"]
    text = "build runner: release %s, %s since %s" % (short(release), record["state"], record["since"])
    if live is None or not COMMIT_RE.match(live) or release == live:
        return text, False
    if record["state"] == "busy":
        return text + "; it exits for release %s after this step" % short(live), False
    if flipped is not None and now - flipped < RUNNER_GRACE:
        return text + "; it exits for release %s at its next poll" % short(live), False
    return text + ", older than the live release %s: sudo systemctl restart awb-buildd.service" % short(live), True


def has_takeover(tree, rel: str) -> bool:
    """The module of a daemon in the target tree knows `--takeover` (the hand-over of T2)."""
    if rel not in tree.files():
        return False
    try:
        mod = ast.parse(tree.read(rel))
    except SyntaxError:
        return False
    return any(isinstance(n, ast.Constant) and n.value == "--takeover" for n in ast.walk(mod))


# --------------------------------------------------------------------------- from changed files to units


@dataclass
class UnitMap:
    units: dict[str, dict]
    imap: ImportMap
    argvs: dict[str, list[str] | None]
    entries: dict[str, set[str] | None]
    closures: dict[str, set[str] | None]
    reached: set[str]                 # every file some unit imports, on the installed or on the template map

    def effects(self, changed: list[str]) -> "Effects":
        return map_changes(changed, self.units, self.closures, self.entries, self.reached)


def unit_map(tree, installed: dict[str, list[str] | None] | None = None, root: Path = OPT) -> UnitMap:
    """The units of a tree and the closure of each, from the installed ExecStart lines (`installed`, None for the
    template map). A socket unit starts the service its Service= line names, else the one of its name."""
    units = templates(tree)
    imap = import_map(tree)

    def with_sockets(argv: dict) -> dict:
        argv = dict(argv)
        for u in units:
            if u.endswith(".socket"):
                argv[u] = argv.get(socket_service(tree, units, u))
        return argv

    t_argv = with_sockets(template_entries(tree, units))
    argvs = with_sockets(installed) if installed is not None else t_argv
    entries = {u: entry_files(argvs.get(u), imap, root) for u in units}
    closures = {u: imap.closure(entries[u]) if entries[u] else None for u in units}
    for u in held_sockets(tree, units):
        # the service holds this socket itself (Sockets=) and keeps it across its own restart: no code restarts it
        entries[u], closures[u] = None, set()
    reached = set().union(*[c for c in closures.values() if c])
    for u in units:
        e = entry_files(t_argv.get(u), imap, root)
        reached |= imap.closure(e) if e else set()
    return UnitMap(units, imap, argvs, entries, closures, reached)


@dataclass
class Effects:
    units: dict[str, list[str]]       # unit -> the changed files that restart it
    templates: set[str]               # units whose template or drop-in changed
    sync: bool
    unmapped: list[str]
    every: list[str]                  # files that restart every unit


def map_changes(changed: list[str], units: dict[str, dict], closures: dict[str, set[str] | None],
                entries: dict[str, set[str] | None], reached: set[str] | None = None) -> Effects:
    """Which units a list of changed files restarts. `closures[unit]` is None when its entry could not be read:
    every change of the package restarts it. `reached` is every file some unit imports on the installed map or on
    the template map: a module only a template entry reaches (a unit this host runs differently) is mapped and
    restarts nothing here; a module neither reaches is unmapped and restarts every unit."""
    eff = Effects({}, set(), False, [], [])
    if reached is None:
        reached = set().union(*[c for c in closures.values() if c])

    def add(unit: str, rel: str) -> None:
        eff.units.setdefault(unit, []).append(rel)

    for rel in changed:
        unit = template_of(rel, units)
        if unit:
            add(unit, rel)
            eff.templates.add(unit)
            continue
        if any(rel.startswith(folder) for folder in PACKAGE_DATA) and not rel.endswith(".py"):
            continue
        if rel.startswith("awb/"):
            hit = [u for u, c in closures.items() if c is None or rel in c]
            for u in hit:
                add(u, rel)
            if rel in SYNC_FILES:
                eff.sync = True
            if rel not in reached and rel not in COMMAND_ONLY:
                eff.unmapped.append(rel)
                eff.every.append(rel)
            continue
        rule = next((effects for prefix, effects in RULES
                     if rel == prefix or (prefix.endswith("/") and rel.startswith(prefix))), None)
        if rule is None and "/" not in rel and rel.endswith(".md"):
            rule = ()
        if rule is None:
            eff.unmapped.append(rel)
            eff.every.append(rel)
            continue
        if "all" in rule:
            eff.every.append(rel)
        if "sync" in rule:
            eff.sync = True
        if "rules" in rule:
            for u, e in entries.items():
                c = closures.get(u)
                if (e and e & RULES_ENTRIES) or (c and c & RULES_IMPORTERS):
                    add(u, rel)
    if eff.every:
        for u in units:
            for rel in eff.every:
                if rel not in eff.units.get(u, []):
                    add(u, rel)
    return eff


# --------------------------------------------------------------------------- the journal


def read_journal(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_journal(path: Path, data: dict) -> None:
    tmp = path.with_name(".%s.next" % path.name)
    if tmp.is_symlink() or tmp.exists():         # a leftover or a planted link: never written through
        if tmp.is_dir() and not tmp.is_symlink():
            shutil.rmtree(tmp)
        else:
            tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def live_release(root: Path) -> str | None:
    """The release `src` points at, "plain" for the folder of before T1, None without one."""
    src = root / "src"
    if src.is_symlink():
        return os.path.basename(os.readlink(src).rstrip("/"))
    if src.is_dir():
        return "plain"
    return None


def read_build_pending(root: Path) -> str | None:
    """The release whose build side a deploy left out (BUILD-PENDING), "unknown" for a file that names none, None
    when nothing is pending."""
    try:
        fd = os.open(Path(root) / BUILD_PENDING, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError:
        return "unknown"
    try:
        word = os.read(fd, 100).decode("ascii", "replace").strip()
    finally:
        os.close(fd)
    return word if COMMIT_RE.match(word) else "unknown"


def write_build_pending(root: Path, target: str) -> None:
    """BUILD-PENDING (root, 644) names the target: written under a new name, never through a link and renamed."""
    path = Path(root) / BUILD_PENDING
    tmp = Path(root) / (".%s.tmp" % BUILD_PENDING)
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    try:
        os.write(fd, ("%s\n" % target).encode("ascii"))
        os.fchmod(fd, 0o644)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def build_pending_line(root: Path) -> str | None:
    """The status line of a build side a deploy left out, None when nothing is pending."""
    pend = read_build_pending(root)
    if pend is None:
        return None
    return ("build side: pending from release %s (the home template and the rest of the build root): the next sudo "
            "awb deploy or the build runner's next start applies it once no task unit runs; sudo awb deploy "
            "--wait-build waits for the task" % short(pend))


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def monotonic_us() -> int:
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC) // 1000


# --------------------------------------------------------------------------- the plan (as the owner)


@dataclass
class Options:
    dry_run: bool = False
    all: bool = False
    only: list[str] = field(default_factory=list)
    restart: bool = False
    to: str | None = None
    rollback: bool = False
    mirrors: list[str] = field(default_factory=list)
    task: str | None = None
    wait_build: bool = False
    force: bool = False


# --------------------------------------------------------------------------- the deploy by task (self-build SB4)

TASK_ID_RE = re.compile(r"B-[0-9]{3,4}")              # awb.build.ID_RE (a test pins the two)
TASK_STATE_RE = re.compile(r"[a-z][a-z0-9 :._-]{0,70}")
TASK_DEPLOYABLE = ("done", "green", "held: push refused", "held: push pending")
"""The states whose commit the runner already put on main of main.git (DESIGN.md section 3 step 8)."""
TASK_FILE_MAX = 512


def build_root(host: Host) -> Path:
    """The folder of the self-build: the host's (tests), AWB_BUILD_ROOT (tests), else the host file's."""
    if host.build_root is not None:
        return Path(host.build_root)
    env = os.environ.get("AWB_BUILD_ROOT")
    return Path(env) if env else config.build_root()


def main_git(host: Host) -> Path:
    return build_root(host) / "main.git"


def build_runs(host: Host) -> Path:
    """The runner's records: AWB_BUILD_RUNS (tests, as awb.build.runs_dir), else <build_root>/runs."""
    env = os.environ.get("AWB_BUILD_RUNS")
    return Path(env) if env and host.build_root is None else build_root(host) / "runs"


def pull_line(host: Host) -> str:
    return "git pull --rebase %s main" % main_git(host)


def _task_file(path: Path) -> str | None:
    """A small record file of the runner: a regular file of this uid, never through a link, ASCII; else None."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_size > TASK_FILE_MAX:
            return None
        data = os.read(fd, TASK_FILE_MAX + 1)
    finally:
        os.close(fd)
    try:
        return data.decode("ascii")
    except UnicodeDecodeError:
        return None


def task_record(tid: str, runs: Path) -> tuple[int, str, str | None]:
    """(run number, state, green commit) of the newest run of a task, read as awb.build reads it; Refused for an id
    that is malformed or has no run."""
    if not TASK_ID_RE.fullmatch(tid or ""):
        raise Refused("--task takes an id like B-012")
    base = Path(runs) / tid
    try:
        names = os.listdir(base)
    except OSError:
        names = []
    numbers = [int(n) for n in names if n.isdigit() and not n.startswith("0") and len(n) <= 6
               and (base / n).is_dir() and not (base / n).is_symlink()]
    if not numbers:
        raise Refused("task %s has no run in %s: an unknown id" % (tid, runs))
    n = max(numbers)
    raw = _task_file(base / str(n) / "state") or ""
    state = raw.split("\n", 1)[0].split("\t", 1)[0]
    if not TASK_STATE_RE.fullmatch(state):
        state = "unknown"
    commit = (_task_file(base / str(n) / "commit") or "").strip()
    return n, state, commit if COMMIT_RE.match(commit) else None


def _is_ancestor(run: Callable, repo: Path, older: str, newer: str) -> bool:
    res = run(["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer], capture_output=True)
    if res.returncode not in (0, 1):
        raise Refused("git merge-base failed in the repository")
    return res.returncode == 0


def owner_task(opts: Options, repo: Path, host: Host) -> tuple[str, str]:
    """`--task ID` in the owner child: the green commit of the task as the target, and the note for the plan. Fetches
    main of main.git and fast-forwards the owner's main to it (a dry run fetches only). Every refusal comes before
    his copy moves."""
    run, tid = host.runner, opts.task or ""
    n, state, green = task_record(tid, build_runs(host))
    if state not in TASK_DEPLOYABLE:
        raise Refused("task %s run %d is %s, not done: nothing of it is on main" % (tid, n, state))
    if green is None:
        raise Refused("task %s run %d records no green commit" % (tid, n))
    if git(run, repo, "status", "--porcelain").strip():
        raise Refused("the working tree has changes: commit them, then %s" % pull_line(host))
    branch = run(["git", "-C", str(repo), "symbolic-ref", "--quiet", "HEAD"], capture_output=True, text=True)
    if branch.returncode != 0 or branch.stdout.strip() != "refs/heads/main":
        raise Refused("your copy is not on main: git switch main, then %s" % pull_line(host))
    source = main_git(host)
    if not (source / "HEAD").is_file():
        raise Refused("there is no %s: the build side is not set up" % source)
    res = run(["git", "-C", str(repo), "fetch", "--quiet", "--no-tags", "--no-recurse-submodules", str(source),
               "refs/heads/main"], capture_output=True, text=True)
    if res.returncode != 0:
        raise Refused("git fetch of main from %s failed" % source)
    main = git(run, repo, "rev-parse", "--verify", "--quiet", "FETCH_HEAD^{commit}").strip()
    head = git(run, repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").strip()
    if not (COMMIT_RE.match(main) and COMMIT_RE.match(head)):
        raise Refused("main of %s names no commit" % source)
    ahead = int(git(run, repo, "rev-list", "--count", "%s..%s" % (main, head)).strip() or 0)
    if ahead:
        raise Refused("your main has %d commit(s) main.git lacks: %s, then git push %s HEAD:main"
                      % (ahead, pull_line(host), source))
    if not _commit_known(run, repo, green) or not _is_ancestor(run, repo, green, main):
        raise Refused("the green commit %s of task %s is not on main of %s" % (short(green), tid, source))
    live = live_release(host.root)
    if live and COMMIT_RE.match(live) and live != green and _commit_known(run, repo, live) \
            and _is_ancestor(run, repo, green, live):
        raise Refused("task %s is live already: its commit %s is in the deployed %s" % (tid, short(green), short(live)))
    if opts.dry_run:
        note = "task %s run %d: green commit %s on main %s; your main %s would be fast-forwarded" % (
            tid, n, short(green), short(main), short(head)) if head != main else \
            "task %s run %d: green commit %s on main %s, your main is there" % (tid, n, short(green), short(main))
        return green, note
    if head != main:
        res = run(["git", "-C", str(repo), "merge", "--ff-only", "--quiet", main], capture_output=True, text=True)
        if res.returncode != 0:
            raise Refused("the fast-forward of your main to %s failed: %s" % (short(main), pull_line(host)))
        return green, "task %s run %d: green commit %s; your main fast-forwarded %s..%s from main.git" % (
            tid, n, short(green), short(head), short(main))
    return green, "task %s run %d: green commit %s on main %s, your main is there" % (tid, n, short(green), short(main))


def _commit_known(run: Callable, repo: Path, commit) -> bool:
    return isinstance(commit, str) and COMMIT_RE.match(commit) is not None and run(
        ["git", "-C", str(repo), "cat-file", "-e", "%s^{commit}" % commit], capture_output=True).returncode == 0


def older_release_units(journal: dict | None, live, first: bool, units: dict[str, dict], show: dict[str, dict],
                        argvs: dict[str, list[str] | None], changed_units: set[str]) -> set[str]:
    """The active services that run a release older than the live one (Q-0002): the main process started before
    the switch of the last deploy (ExecMainStartTimestampMonotonic before its `flip`, same boot) and the journal
    does not record the unit on the live release. Their closure did not change, so no other rule restarts them,
    and their release is neither the target nor the live one, so the retention would remove it under them
    (the gateway kept the code of a pruned release; needrestart flagged it and the monitor saw the portal down).
    A socket has no code, a daemon of DAEMON_ORDER has its reload and its own line (`daemon_code`)."""
    if first or journal is None or not isinstance(live, str) or journal.get("boot") != boot_id():
        return set()
    flip_at = journal.get("flip")
    if isinstance(flip_at, bool) or not isinstance(flip_at, int) or flip_at <= 0:
        return set()
    ran = journal.get("running") if isinstance(journal.get("running"), dict) else {}
    out = set()
    for u, info in units.items():
        if u.endswith(".socket") or info["kind"] not in ("service", "web") or u in changed_units:
            continue
        if daemon_kind(argvs.get(u)) is not None:
            continue
        s = show.get(u) or {}
        if not is_installed(s) or s.get("ActiveState") != "active":
            continue
        try:
            started = int(s.get("ExecMainStartTimestampMonotonic") or 0)
        except ValueError:
            continue
        if 0 < started < flip_at and ran.get(u) != live:
            out.add(u)
    return out


def web_side_units(install_units: set[str], web: bool, units: dict[str, dict], show: dict[str, dict],
                   argvs: dict[str, list[str] | None], changed_units: set[str]) -> set[str]:
    """The active services of the web side that run the release before this one (Q-0002, second step): a service
    a `restart` line of seal/web/install.sh names (`install_units`, the units `install.sh --only` restarts) whose
    main process started before this deploy's switch, which is every running one at plan time. It restarts in the
    same deploy, so needrestart is clean right after it (the gateway started after the last switch and was only
    caught one deploy later). Only with the web side live; a socket, a daemon of DAEMON_ORDER and the build runner
    keep their own rules, a timer's oneshot its next run."""
    if not web:
        return set()
    out = set()
    for u in install_units:
        if u.endswith(".socket") or u not in units or u in changed_units:
            continue
        if daemon_kind(argvs.get(u)) is not None or is_build_runner(argvs.get(u)):
            continue
        s = show.get(u) or {}
        if not is_installed(s) or s.get("ActiveState") != "active":
            continue
        try:
            started = int(s.get("ExecMainStartTimestampMonotonic") or 0)
        except ValueError:
            continue
        if started > 0:
            out.add(u)
    return out


def owner_plan(opts: Options, repo: Path, host: Host, tree=None) -> dict:
    """The plan of a deploy, computed as the owner from the repository, the journal, systemd and the daemons. One
    JSON object; root validates it before use."""
    run = host.runner
    notes: list[str] = []
    task_target = None
    if opts.task:
        task_target, note = owner_task(opts, repo, host)
        notes.append(note)
    if git(run, repo, "status", "--porcelain").strip():
        raise Refused("the working tree has changes: commit first")
    journal = read_journal(host.journal)
    live = live_release(host.root)
    if task_target:
        want = task_target
    elif opts.rollback:
        prev = (journal or {}).get("previous")
        if not (isinstance(prev, str) and COMMIT_RE.match(prev)):
            raise Refused("there is no earlier release to roll back to")
        want = prev
    else:
        want = opts.to or "HEAD"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/@{}^~+-]{0,199}", want) or ".." in want:
        # git would read "-x" as an option and a range or a control character is no single commit
        raise Refused("--to names no commit of the repository" if opts.to else "the target names no commit")
    res = run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", "%s^{commit}" % want],
              capture_output=True, text=True)
    target = res.stdout.strip()
    if res.returncode != 0 or not COMMIT_RE.match(target):
        raise Refused("--to names no commit of the repository" if opts.to else "the target names no commit")
    target_time = git(run, repo, "log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M", target).strip()

    def known(commit) -> bool:
        return _commit_known(run, repo, commit)

    first = live in (None, "plain")
    # the two refusals of SB4: the deployed commit is read with the journal (what `src` points at); without a
    # journal the old note below stands
    deployed = None
    if not first and journal is not None:
        deployed = live if isinstance(live, str) and COMMIT_RE.match(live) else journal.get("target")
        deployed = deployed if isinstance(deployed, str) and COMMIT_RE.match(deployed) else None
    if deployed is not None:
        if not known(deployed):
            raise Refused("the deployed commit %s is no commit of this repository: %s, then deploy again"
                          % (short(deployed), pull_line(host)))
        if not (opts.rollback or opts.to) and not _is_ancestor(run, repo, deployed, target):
            raise Refused("the target %s does not descend from the deployed commit %s: %s (or name it with --to "
                          "COMMIT)" % (short(target), short(deployed), pull_line(host)))
    interrupted = False
    pending_last: list[str] = []
    base = None
    if first:
        notes.append("first deploy: the plain folder becomes releases/%s, every unit restarts" % PRE_DEPLOY
                     if live == "plain" else "first deploy: no release is live, every unit restarts")
    elif journal is None:
        notes.append("no journal: every unit restarts")
    else:
        interrupted = journal.get("state") != "done" or live != journal.get("target")
        if interrupted:
            notes.append("the last run was interrupted: every unit it planned is pending again")
            base = journal.get("previous")
            pending_last = sorted({u for u, e in (journal.get("units") or {}).items()
                                   if isinstance(e, dict) and e.get("action") in ("restart", "reload")}
                                  | set(journal.get("pending") or []))
        else:
            base = journal.get("target")
            pending_last = sorted(set(journal.get("pending") or []))
        if not known(base):
            notes.append("the deployed release is not a commit of this repository: every unit restarts")
            base = None
    pend = read_build_pending(host.root)
    if pend is not None:
        notes.append("the build side of release %s is pending: this deploy applies it unless a task unit runs"
                     % short(pend))
    if tree is None:
        tree = GitTree(repo, target, run)
    units = templates(tree)
    show = systemd_show(run, list(units))
    web = any(is_installed(show[u]) and str(host.root) in show[u].get("ExecStart", "")
              for u, info in units.items() if info["kind"] == "web")
    um = unit_map(tree, {u: installed_argv(show[u]) if is_installed(show[u]) else None for u in units}, host.root)
    imap, argvs = um.imap, um.argvs
    changed: list[str] = []
    if base is not None:
        changed = [x for x in git(run, repo, "diff", "--name-only", base, target).splitlines() if x]
    eff = um.effects(changed)

    stale: set[str] = set()
    if journal and journal.get("boot") == boot_id() and isinstance(journal.get("flip"), int):
        for u, e in (journal.get("units") or {}).items():
            if u in show and isinstance(e, dict) and e.get("action") in ("restart", "reload"):
                try:
                    started = int(show[u].get("ExecMainStartTimestampMonotonic") or 0)
                except ValueError:
                    started = 0
                if is_installed(show[u]) and not u.endswith(".socket") and 0 < started < journal["flip"] \
                        and u not in eff.units:
                    stale.add(u)
    older = older_release_units(journal, live, first, units, show, argvs, set(eff.units))
    install_units = install_sh_units(tree.read("seal/web/install.sh")) if "seal/web/install.sh" in tree.files() \
        else set()
    web_now = web_side_units(install_units, web, units, show, argvs, set(eff.units))
    daemons = (host.daemons or owner_daemon_states)()
    timed = oneshot_units(tree, units)
    held = held_sockets(tree, units)
    # a service its socket starts on the first call is never waited for: it stays inactive until then, also when
    # only its code changed and its socket did not restart
    activated = sorted({socket_service(tree, units, u) for u in units if u.endswith(".socket") and u not in held}
                       & set(units))
    plan_units = []
    build_wanted = False
    for u, info in units.items():
        kind = daemon_kind(argvs[u]) if info["kind"] == "service" else None
        kind = kind or info["kind"]
        installed = is_installed(show[u])
        reason, action = "", "unchanged"
        if not installed or (info["kind"] == "web" and not web):
            action = "not installed"
            reason = "no installed unit" if not installed else "the web side runs outside %s" % host.root
        elif first or base is None or opts.all:
            action, reason = "restart", "--all" if opts.all else "every unit"
        elif u in eff.units:
            action, reason = "restart", " ".join(sorted(set(eff.units[u]))[:4]) + (
                " and more" if len(set(eff.units[u])) > 4 else "")
        elif u in pending_last:
            action, reason = "restart", "pending from the last run"
        elif u in stale:
            action, reason = "restart", "started before the last flip"
        elif u in older:
            action, reason = "restart", "runs an older release (started before the switch to %s)" % short(live)
        elif u in web_now:
            action, reason = "restart", "runs the release before this one"
        if opts.only:
            if u in opts.only and installed and action != "not installed":
                if action == "unchanged":
                    action, reason = "restart", "named with --only"
            elif action != "not installed":
                action, reason = "unchanged", "not named with --only"
        if action == "restart" and u in timed:
            action, reason = "unchanged", "a timer starts it; the next run takes the new code"
        if action == "restart" and kind in DAEMON_ORDER:
            action, reason = _reload_or_restart(kind, u, show[u], daemons.get(kind) or {}, tree, imap, opts,
                                                u in eff.templates, reason)
        if action == "restart" and is_build_runner(argvs[u]):
            action, reason, wanted = build_runner_action(show[u], run, reason)
            build_wanted = build_wanted or wanted
        plan_units.append({"unit": u, "kind": kind, "action": action, "reason": reason, "installed": installed})
    for name in opts.only:
        if name not in units:
            raise Refused("--only names a unit that has no template")
        if not is_installed(show[name]):
            raise Refused("--only names a unit that is not installed")
    probes = probe_paths(tree, units, show)
    # a daemon left on an older release: did any file its unit imports change since that release?
    daemon_code = {}
    for pu in plan_units:
        r = (daemons.get(pu["kind"]) or {}).get("release") if pu["kind"] in DAEMON_ORDER else None
        if pu["installed"] and isinstance(r, str) and r != target:
            since = [x for x in git(run, repo, "diff", "--name-only", r, target).splitlines() if x] if known(r) \
                else None
            daemon_code[pu["unit"]] = {"release": r, "code": "changed" if since is None or pu["unit"] in
                                       um.effects(since).units else "unchanged"}
    keep = sorted({r for r in (journal or {}).get("running", {}).values() if isinstance(r, str)}
                  | {d["release"] for d in daemons.values() if d.get("release")})
    asks = released_asks(run, repo, target, deployed if deployed is not None and known(deployed) else None)
    if asks:
        notes.append("%d development ask%s named by a commit close when this release is live"
                     % (len(asks), "" if len(asks) == 1 else "s"))
    return {
        "asks": asks,
        "version": 1,
        "repo": str(repo),
        "target": target,
        "target_time": target_time,
        "commits": git(run, repo, "rev-list", target).splitlines(),
        "deployed": base,
        "live": live if live != "plain" else None,
        "first": bool(first),
        "interrupted": bool(interrupted),
        "rollback": bool(opts.rollback),
        "journal": (journal or {}).get("state") or "none",
        "notes": notes,
        "changed": changed,
        "unmapped": eff.unmapped,
        "sync": bool(eff.sync and not opts.only),
        "dry_failed": dry_failed_wanted(changed) and not opts.only,
        "sync_reason": next((c for c in changed if c.startswith(("rules/", "seal/work-claude/")) or c in SYNC_FILES),
                            ""),
        "web": bool(web),
        "units": plan_units,
        "pending_last": pending_last,
        "daemons": {k: {"state": v.get("state", "unknown"), "since": v.get("since"), "release": v.get("release"),
                        "codes": v.get("codes"), "aliases": v.get("aliases")} for k, v in daemons.items()},
        "probes": probes,
        "daemon_code": daemon_code,
        "activated": activated,
        "keep": keep,
        "build_restart_wanted": build_wanted,
        "build_busy": active_task_units(run),
        "install_units": sorted(install_units),
    }


DRY_FAILED_PREFIXES = ("awb/intake", "awb/extract", "rules/")
"""A change under these paths wishes the dry run of failed imports after the deploy (awb/dryfailed.py)."""


def dry_failed_wanted(changed: list[str]) -> bool:
    """True when the diff of the deploy touches the intake, the readers or the rules."""
    return any(c.startswith(DRY_FAILED_PREFIXES) for c in changed)


# --------------------------------------------------------------------------- the gate over deployed..target (G2)


def released_asks(run: Callable, repo: Path, target: str, deployed: str | None = None) -> list[str]:
    """The handles of the open development asks (awb dev ask) that a commit of this release names in its message; the
    deploy closes them when it ends well (Q-0007). The commits of the release are deployed..target, as the gate reads
    them: a commit that went live before settled what it named then, and an ask that was opened again, or a
    follow-up written after that release, waits for a new commit. Without a deployed commit every commit the target
    reaches counts. Read as the owner; nothing of an ask but its handle leaves."""
    from awb import devask

    try:
        wanted = devask.open_handles(config.paths())
        if not wanted:
            return []
        span = "%s..%s" % (deployed, target) if deployed else target
        named = devask.handles_in(git(run, repo, "log", "--format=%B", span))
    except (Refused, OSError, ValueError, devask.AskError):
        return []
    return sorted(wanted & named)


def owner_gate(repo: Path, deployed: str | None, target: str, register_path: Path | None = None) -> dict:
    """The commit gate over the commits the deploy would make root code: deployed..target, or every commit the
    target reaches when no release is deployed. The deploy is inside: no content check and no register
    (`register_path` is kept for the callers and ignored). The verdict: `from`, `to`, `commits` (the count) and
    `findings`, a list of (commit id, class, where, count) with `where` "message" (the commit message) or "file". A
    value never leaves the gate; a gate that cannot run is Refused."""
    from awb import gate

    try:
        commits = gate.range_commits(repo, deployed, target)
        findings = gate.scan_commits(repo, commits, None, inside=True)
    except gate.GateError as err:
        raise Refused("the gate could not run (%s): nothing was changed" % err) from None
    counts: dict[tuple[str, str, str], int] = {}
    for f in findings:
        if f.file.startswith("commit "):
            commit, where = f.file[len("commit "):], "message"
        else:
            commit, where = f.file.split(":", 1)[0], "file"
        key = (commit, f.cls, where)
        counts[key] = counts.get(key, 0) + 1
    return {"from": deployed, "to": target, "commits": len(commits),
            "findings": [(c, cls, where, n) for (c, cls, where), n in sorted(counts.items())]}


def gate_note(verdict: dict) -> str:
    """The one line of the plan that carries the verdict, printed as a note."""
    span = "%s..%s" % (short(verdict["from"]), short(verdict["to"])) if verdict["from"] else \
        "up to %s (no deployed commit: the whole history)" % short(verdict["to"])
    n = verdict["commits"]
    found = sum(x[3] for x in verdict["findings"])
    result = "clean" if not found else "%d finding%s" % (found, "" if found == 1 else "s")
    return "gate: %d commit%s %s, %s" % (n, "" if n == 1 else "s", span, result)


def gate_refusal(verdict: dict) -> str:
    """The refusal: the commit and the class of every finding, a count, never a value or a path."""
    by_commit: dict[str, list[str]] = {}
    for commit, cls, where, n in sorted(verdict["findings"]):
        by_commit.setdefault(commit, []).append("%s%s x%d" % (cls, " in the message" if where == "message" else "", n))
    return "the gate refuses the target %s: %s; nothing was changed" % (
        short(verdict["to"]), "; ".join("commit %s: %s" % (c[:7], ", ".join(w)) for c, w in by_commit.items()))


def owner_gated_plan(opts: Options, repo: Path, host: Host, show: bool = False) -> dict:
    """The plan with the gate's verdict as a note, or Refused with the commit and the class of every finding. With
    `show` (the dry run as the owner) the plan is printed before the refusal; the plan child of root prints
    nothing, root shows its refusal."""
    plan = owner_plan(opts, repo, host)
    run_gate = host.gate if host.gate is not None else owner_gate
    verdict = run_gate(repo, plan["deployed"], plan["target"])
    plan["notes"].append(gate_note(verdict))
    if verdict["findings"]:
        if show:
            for line in plan_lines(plan, True):
                say(line)
        raise Refused(gate_refusal(verdict))
    return plan


def can_open(path: str) -> bool:
    """True when this user may connect to the socket at `path`: it may search the folder and write the socket."""
    if not _access(os.path.dirname(path) or "/", os.X_OK):
        return False
    return not os.path.lexists(path) or _access(path, os.W_OK)


_access = os.access


def probe_paths(tree, units: dict[str, dict], show: dict[str, dict]) -> dict[str, str]:
    """{socket unit: the path the owner probes it on}. A socket the owner may not open (the gateway's front, root's
    with the tunnel's group, D-FRONT) is proven through a socket of the same service the owner may open: the
    gateway's status socket, which answers any GET (seal/web/README.md). The gateway binds the front before it
    serves the status socket and exits when it cannot, so an answer there proves both. A socket with no such
    sibling is not probed."""
    listen = {}
    for u in units:
        if u.endswith(".socket") and is_installed(show[u]):
            m = re.match(r"(/run/[A-Za-z0-9._/-]+)", show[u].get("Listen", ""))
            if m:
                listen[u] = m.group(1)
    probes = {}
    for u, path in sorted(listen.items()):
        if can_open(path):
            probes[u] = path
            continue
        service = socket_service(tree, units, u)
        other = next((p for v, p in sorted(listen.items()) if v != u and socket_service(tree, units, v) == service
                      and can_open(p)), None)
        if other:
            probes[u] = other
    return probes


def _reload_or_restart(kind, unit, show, state, tree, imap, opts, template_changed, reason) -> tuple[str, str]:
    """reload only when every condition of the hand-over holds (design 3.2), else restart with the reason."""
    module = None
    sub = {"vault": "vault", "keys": "keys"}[kind]
    if sub in imap.delegated:
        module = "awb/%s.py" % imap.delegated[sub].replace(".", "/")
    why = None
    if opts.restart:
        why = "--restart"
    elif show.get("ActiveState") != "active":
        why = "inactive"
    elif template_changed:
        why = "the unit file changed"
    elif show.get("CanReload") != "yes":
        why = "the installed unit has no reload"
    elif "reload" not in (state.get("ops") or []):
        why = "the running daemon predates the hand-over"
    elif not module or not has_takeover(tree, module):
        why = "the target has no hand-over"
    if why:
        return "restart", "%s (%s)" % (reason, why) if reason else why
    return "reload", reason


def owner_keys():
    """The client of the key service. The core reaches the platform package the way cli.py does, through the module
    of the delegated command."""
    import importlib

    from awb.cli import DELEGATED

    return importlib.import_module("awb.%s" % DELEGATED["keys"][0])


def owner_daemon_states() -> dict[str, dict]:
    """The state of the two daemons over their admin sockets, as the owner. No answer means down."""
    from awb import vault

    keys = owner_keys()

    out: dict[str, dict] = {}
    try:
        ans = vault.admin_call("status")
        out["vault"] = {"state": ans.get("state") if ans.get("state") in STATES else "unknown",
                        "since": vault.since_or_none(ans.get("since")), "codes": ans.get("codes"),
                        "release": _release_word(ans.get("release")), "ops": ans.get("ops") or []}
    except vault.VaultError:
        out["vault"] = {"state": "down"}
    try:
        ans = keys.request(keys.admin_socket(), {"op": "status"}, timeout=10)
        if ans.get("ok"):
            tenants = ans.get("tenants") or {}
            out["keys"] = {"state": "unlocked" if tenants else "locked", "aliases": sorted(tenants),
                           "release": _release_word(ans.get("release")), "ops": ans.get("ops") or []}
        else:
            out["keys"] = {"state": "unknown"}
    except keys.KeysError:
        out["keys"] = {"state": "down"}
    return out


def _release_word(value) -> str | None:
    """The release a daemon reports: a commit id, the name of its release folder or a real path to one."""
    if not isinstance(value, str):
        return None
    word = os.path.basename(value.rstrip("/"))
    return word if COMMIT_RE.match(word) or word == PRE_DEPLOY else None


# --------------------------------------------------------------------------- validation (as root)


def _plain(value, limit: int = 300) -> bool:
    return isinstance(value, str) and len(value) <= limit and all(c.isprintable() for c in value)


def probe_ok(path) -> bool:
    """A socket path under /run that no component climbs out of (the plan's probes and the status child's)."""
    return isinstance(path, str) and PROBE_RE.match(path) is not None and ".." not in path


def printable(text: str, limit: int = 2000) -> str:
    """The tail of a child's output as root relays it: control characters (a terminal escape) become "?"."""
    return "".join(c if c.isprintable() or c == "\n" else "?" for c in text[-limit:])


def validate_plan(plan, allowed_units: set[str]) -> dict:
    """The plan as root may use it, or Refused. Commit ids are 40 hex characters, unit names come from the
    template set of the installed release (a unit the target adds may only be `not installed`), actions and kinds
    from fixed sets, flags are booleans and every text is printable."""
    def bad(what):
        raise Refused("the plan does not validate (%s): a bug, nothing was changed" % what)

    if not isinstance(plan, dict):
        bad("not an object")
    if not isinstance(plan.get("target"), str) or not COMMIT_RE.match(plan["target"]):
        bad("target")
    commits = plan.get("commits", [plan["target"]])
    if (not isinstance(commits, list) or plan["target"] not in commits
            or not all(isinstance(c, str) and COMMIT_RE.fullmatch(c) for c in commits)):
        bad("commits")
    for key in ("deployed", "live"):
        v = plan.get(key)
        if v is not None and not (isinstance(v, str) and (COMMIT_RE.match(v) or v == PRE_DEPLOY)):
            bad(key)
    for key in ("first", "interrupted", "rollback", "sync", "web"):
        if not isinstance(plan.get(key), bool):
            bad(key)
    if not isinstance(plan.get("dry_failed", False), bool):
        bad("dry_failed")
    if not isinstance(plan.get("build_restart_wanted", False), bool):
        bad("build_restart_wanted")
    busy = plan.get("build_busy", [])
    if busy is not None and not (isinstance(busy, list) and all(isinstance(x, str) and TASK_UNIT_RE.match(x)
                                                               for x in busy)):
        bad("build_busy")
    inst = plan.get("install_units", [])
    if not (isinstance(inst, list) and all(isinstance(x, str) and UNIT_RE.match(x) for x in inst)):
        bad("install_units")
    for key in ("changed", "unmapped", "notes", "pending_last", "keep"):
        if not isinstance(plan.get(key), list) or not all(_plain(x) for x in plan[key]):
            bad(key)
    from awb import devask

    asks = plan.get("asks", [])
    if not isinstance(asks, list) or not all(isinstance(x, str) and devask.HANDLE_RE.fullmatch(x) for x in asks):
        bad("asks")
    if not all(COMMIT_RE.match(x) or x == PRE_DEPLOY for x in plan["keep"]):
        bad("keep")
    for key in ("target_time", "journal", "sync_reason", "repo"):
        if not _plain(plan.get(key, "")):
            bad(key)
    units = plan.get("units")
    if not isinstance(units, list) or not units:
        bad("units")
    seen = set()
    for u in units:
        if not isinstance(u, dict):
            bad("unit")
        name = u.get("unit")
        if not isinstance(name, str) or not UNIT_RE.match(name) or name in seen:
            bad("unit name")
        seen.add(name)
        if u.get("action") not in ACTIONS or u.get("kind") not in KINDS or not isinstance(u.get("installed"), bool):
            bad("unit %s" % name)
        if name not in allowed_units and u["action"] != "not installed":
            bad("unit name")
        if not _plain(u.get("reason", "")):
            bad("reason")
    if not all(isinstance(x, str) and UNIT_RE.match(x) for x in plan["pending_last"]):
        bad("pending_last")
    daemons = plan.get("daemons")
    if not isinstance(daemons, dict) or not set(daemons) <= set(DAEMON_ORDER):
        bad("daemons")
    for d in daemons.values():
        if not isinstance(d, dict) or d.get("state") not in STATES:
            bad("daemon state")
        if d.get("since") is not None and not (isinstance(d["since"], str) and SINCE_RE.match(d["since"])):
            bad("since")
        r = d.get("release")
        if r is not None and not (isinstance(r, str) and (COMMIT_RE.match(r) or r == PRE_DEPLOY)):
            bad("release")
        if d.get("codes") is not None and not isinstance(d["codes"], int):
            bad("codes")
        al = d.get("aliases")
        if al is not None and not (isinstance(al, list) and all(isinstance(a, str) and ALIAS_RE.match(a)
                                                                for a in al)):
            bad("aliases")
    activated = plan.get("activated", [])
    if not isinstance(activated, list) or not all(isinstance(u, str) and u in seen for u in activated):
        bad("activated")
    probes = plan.get("probes")
    if not isinstance(probes, dict) or not all(
            k in seen and isinstance(v, str) and probe_ok(v)
            for k, v in probes.items()):
        bad("probes")
    code = plan.get("daemon_code", {})
    if not isinstance(code, dict) or not all(
            k in seen and isinstance(v, dict) and set(v) == {"release", "code"} and _release_word(v["release"])
            == v["release"] and v["code"] in ("changed", "unchanged") for k, v in code.items()):
        bad("daemon_code")
    return plan


class _SealTree(DirTree):
    """The seal folder of an installed release only (root reads nothing else of it)."""

    def __init__(self, release: Path):
        self.root = Path(release)
        seal = self.root / "seal"
        self._files = sorted(p.relative_to(self.root).as_posix() for p in seal.rglob("*") if p.is_file()) \
            if seal.is_dir() else []


# --------------------------------------------------------------------------- the drop to another user


def child_env(pw, environ: dict) -> dict:
    """The environment of a child that dropped root: built, never inherited."""
    env = {"HOME": pw.pw_dir, "USER": pw.pw_name, "LOGNAME": pw.pw_name, "SHELL": pw.pw_shell or "/bin/sh",
           "PATH": SECURE_PATH, "XDG_RUNTIME_DIR": "/run/user/%d" % pw.pw_uid}
    for key in ("LANG", "TERM"):
        if environ.get(key) and _plain(environ[key], 100):
            env[key] = environ[key]
    tty = _tty()
    if tty:
        env["GPG_TTY"] = tty
    return env


def _tty() -> str | None:
    for fd in (0, 1, 2):
        try:
            return os.ttyname(fd)
        except OSError:
            continue
    return None


def drop(pw, getgrouplist: Callable, groups: bool = True) -> dict:
    """The arguments of subprocess.run that drop root for good to the user `pw`."""
    out = {"user": pw.pw_uid, "group": pw.pw_gid}
    if groups:
        out["extra_groups"] = getgrouplist(pw.pw_name, pw.pw_gid)
    return out


def as_user(runner: Callable, cmd: list[str], pw, environ: dict, cwd, getgrouplist: Callable = os.getgrouplist,
            groups: bool = True, **kw):
    return runner(cmd, env=child_env(pw, environ), cwd=str(cwd), **drop(pw, getgrouplist, groups), **kw)


# --------------------------------------------------------------------------- the entry as root (step 0)


def read_conf(path: Path) -> dict[str, str]:
    out = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


def _under(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip("/") + "/")


@dataclass
class Caller:
    owner: object         # the passwd entry
    work: object | None   # the passwd entry of the work user, None when absent
    repo: Path
    conf: dict


def entry_checks(host: Host) -> Caller:
    """Step 0: each check with its own message; any failure is Refused and nothing ran."""
    if host.geteuid() != 0:
        raise Refused("run it with sudo: sudo awb deploy (awb deploy --dry-run works without)")
    name = host.environ.get("SUDO_USER") or ""
    if not name:
        raise Refused("run it with sudo as the owner (SUDO_USER is empty)")
    if name == "root":
        raise Refused("the owner must be a user, not root")
    conf = read_conf(host.etc / "awb" / "paths.conf")
    work_name = conf.get("work_user") or ""
    if name == work_name:
        raise Refused("the work user cannot deploy")
    if not conf.get("owner"):
        raise Refused("%s names no owner: run seal/setup.sh first" % (host.etc / "awb" / "paths.conf"))
    if name != conf["owner"]:
        raise Refused("only the owner of /etc/awb/paths.conf deploys")
    try:
        owner = host.getpwnam(name)
    except KeyError:
        raise Refused("the owner is not a user of this host") from None
    try:
        work = host.getpwnam(work_name) if work_name else None
    except KeyError:
        work = None
    cwd = Path(os.path.realpath(host.cwd or os.getcwd()))
    home = os.path.realpath(owner.pw_dir)
    if not _under(str(cwd), home) or str(cwd) == home:
        raise Refused("the working folder must lie in the owner's home")
    repo = cwd
    while not (repo / ".git").exists():
        if str(repo) == home or repo.parent == repo:
            raise Refused("the working folder is not a git work tree")
        repo = repo.parent
    if not _under(str(repo), home) or str(repo) == home:
        raise Refused("the working folder is not a git work tree in the owner's home")
    if os.stat(repo).st_uid != owner.pw_uid or os.stat(repo / ".git").st_uid != owner.pw_uid:
        raise Refused("the repository is not owned by the owner")
    module = os.path.realpath(host.module_file)
    if not _under(module, os.path.realpath(host.root)):
        raise Refused("root runs the installed command only: run sudo awb deploy, not a copy of the repository")
    return Caller(owner, work, repo, conf)


def take_lock(run_dir: Path) -> int:
    """The deploy lock: a root file opened O_CREAT 0600, flock on the descriptor, never unlinked, closed on exec.
    The kernel releases it with its holder. Refused with the pid and the start of the holder."""
    path = run_dir / LOCK_NAME
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    except OSError as err:
        raise Refused("the deploy lock %s cannot be opened (%s): a link or no file, nothing was changed"
                      % (path, os.strerror(err.errno or 0))) from None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Refused("the deploy lock %s is not a regular file: nothing was changed" % path)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            text = os.pread(fd, 200, 0).decode("ascii", "replace").split()
        except OSError:
            text = []
        os.close(fd)
        pid = text[0] if text and text[0].isdigit() else "unknown"
        since = text[1] if len(text) > 1 and SINCE_RE.match(text[1]) else "unknown"
        raise Refused("another deploy runs since %s (pid %s)" % (since, pid)) from None
    os.ftruncate(fd, 0)
    os.pwrite(fd, ("%d %s\n" % (os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))).encode(), 0)
    return fd


def vault_busy(vault: str | None) -> bool:
    """True when an intake or an encryption holds the vault lock (probed with a zero wait, released at once)."""
    if not vault:
        return False
    try:
        fd = os.open(vault, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- printing the plan


def restart_wanted_path(host: Host) -> Path:
    return Path(host.build_root if host.build_root is not None else config.build_root()) / "runs" / RESTART_WANTED


def plan_lines(plan: dict, dry: bool) -> list[str]:
    head = "# awb deploy: dry run for the owner, every step is printed, none is run" if dry else \
        "# awb deploy for the owner"
    lines = [head, "# repository %s, target %s (%s), deployed %s" % (plan["repo"], short(plan["target"]),
                                                                   plan["target_time"], short(plan["deployed"]))]
    for note in plan["notes"]:
        lines.append("# " + note)
    d = plan["daemons"]
    lines.append("# journal: %s; %s" % (plan["journal"], "; ".join(
        "%s %s" % (k, _state_word(d[k])) for k in DAEMON_ORDER if k in d)))
    if plan["changed"]:
        shown = plan["changed"][:12]
        lines.append("# %d files changed: %s%s" % (len(plan["changed"]), " ".join(shown),
                                                    " ..." if len(plan["changed"]) > 12 else ""))
    for rel in plan["unmapped"]:
        lines.append("# unmapped: %s, every unit restarts" % rel)
    for u in plan["units"]:
        lines.append(("# %-28s %-14s %s" % (u["unit"], u["action"], u["reason"])).rstrip())
    lines.append("# pending from the last run: %s" % (" ".join(plan["pending_last"]) or "none"))
    if plan.get("build_restart_wanted"):
        lines.append("# the build runner restarts between two tasks: %s is left for it" % RESTART_WANTED)
    busy = plan.get("build_busy", [])
    if busy != []:
        lines.append("# %s: the build side (the home template every task unit binds) waits for the next deploy or "
                     "the runner's next start; --wait-build waits for the task" % (
                         "%s runs" % busy[0] if busy else "the task units could not be listed"))
    return lines


def _state_word(d: dict) -> str:
    s = d.get("state")
    if s == "locked":
        return "locked since %s" % (d.get("since") or "unknown")
    if d.get("release"):
        return "%s, release %s" % (s, short(d["release"]))
    return s or "unknown"


def program_lines(plan: dict, opts: Options, host: Host, owner_name: str, work_name: str) -> list[str]:
    """The steps a real run takes, printed by the dry run."""
    t = plan["target"]
    acting = [u for u in plan["units"] if u["action"] in ("restart", "reload")]
    daemons = [u for kind in DAEMON_ORDER for u in acting if u["kind"] == kind]
    services = [u for u in acting if u["kind"] == "service"]
    web = [u for u in acting if u["kind"] == "web"]
    rel = host.releases / t
    out = ["+ wait until no awb-task-* unit is active, at most %d minutes" % (WAIT_BUILD_TOTAL // 60)] \
        if opts.wait_build else []
    out += ["+ write %s running" % host.journal,
           "+ %s > %s/.%s.tar   # as %s" % (cmdline([host.bin, "deploy", "archive", t]), host.releases, t,
                                            owner_name),
           "+ tar -x --no-same-permissions --no-same-owner -f %s/.%s.tar -C %s/.%s.partial" % (
               host.releases, t, host.releases, t),
           "+ chmod -R go-w %s/.%s.partial; mv -T -- %s/.%s.partial %s" % (host.releases, t, host.releases, t, rel),
           "+ " + cmdline([str(rel / "seal" / "setup.sh"), "--update"] + (
               ["--mirrors", *opts.mirrors] if opts.mirrors else []) + (
               ["--no-build"] if plan.get("build_busy", []) != [] and not opts.wait_build else []))]
    if plan.get("build_busy", []) != []:
        out.append("+ write %s   # the build side is left out%s" % (
            host.root / BUILD_PENDING, ", if a task unit still runs after the wait" if opts.wait_build else ""))
    for u in daemons:
        out.append("+ systemctl %s %s" % (u["action"], u["unit"]))
    by_script, by_systemctl = split_services(plan["web"], services, web, plan.get("install_units"))
    if by_script:
        out.append("+ " + cmdline([str(rel / "seal" / "web" / "install.sh"), "--only"] + [u["unit"] for u in by_script]))
    if by_systemctl:
        out.append("+ systemctl restart %s" % " ".join(u["unit"] for u in by_systemctl))
    socket_services = {u["unit"][:-len(".socket")] + ".service" for u in acting if u["unit"].endswith(".socket")}
    socket_services |= set(plan.get("activated", []))
    watch = [u["unit"] for u in acting if u["unit"] not in socket_services]
    if watch:
        out.append("+ wait until active: %s" % " ".join(watch))
    if any(u["unit"] in plan["probes"] for u in acting):
        out.append("# a socket activated service is proven by one GET on its socket, as %s" % owner_name)
    restarted = {u["kind"] for u in daemons if u["action"] == "restart"}
    if "vault" in restarted:
        out.append("# the vault passphrase is asked once (restart)%s" % (
            "" if "keys" in restarted else "; the key service keeps its keys"))
    elif any(u["kind"] == "vault" and u["action"] == "reload" for u in daemons):
        out.append("# the vault passphrase is not asked: the reload keeps it")
    if "keys" in restarted:
        out.append("# the keys are loaded again from the password store (restart)")
    if plan.get("build_restart_wanted"):
        out.append("+ write %s   # the build runner exits between two tasks" % restart_wanted_path(host))
    if plan["sync"]:
        out.append("+ awb projects sync   # as %s, %s changed" % (work_name, plan["sync_reason"]))
    out.append("+ awb vault status; awb keys status   # as %s" % owner_name)
    out.append(page_plan_line(host, t, owner_name))
    if plan.get("dry_failed"):
        out.append("+ awb import --dry-failed --want %s   # as %s, the intake changed: the timer runs the dry run "
                   "of failed imports" % (short(plan["target"]), owner_name))
    return out


def page_web_root(host: Host) -> Path:
    """The folder of the live console page (config.WEB_PAGE_DIR, publish.SRV of the platform package; a test holds
    the two equal). The core imports nothing of awb.tcp, so the page step runs `awb web publish --release-page`."""
    return Path(host.web_root) if host.web_root is not None else config.WEB_PAGE_DIR


def page_plan_line(host: Host, target: str, owner_name: str) -> str:
    """What the page step would do, for the dry run (the release is not extracted yet, so its bytes are not read)."""
    root = page_web_root(host)
    if not root.is_dir():
        return "# page skipped (no %s on this host)" % root
    return ("+ publish %s of the release as %s when its bytes differ from the live page   # checked as %s like awb "
            "web publish FILE, the live page kept as index.html.before-deploy-%s; a refusal keeps the live page"
            % (PAGE, root / "index.html", owner_name, short(target)))


# --------------------------------------------------------------------------- the run (as root)


class Run:
    """One real deploy, after the plan validated. Every step prints its command before it runs."""

    def __init__(self, host: Host, caller: Caller, plan: dict, opts: Options):
        self.host, self.caller, self.plan, self.opts = host, caller, plan, opts
        self.target = plan["target"]
        self.journal: dict = {}
        self.restarted_at: float | None = None
        self.failed: list[str] = []
        self.note_lines: list[str] = []
        self.build_held = False
        self.busy: list[str] | None = plan.get("build_busy", [])    # the active task units, None: not listed
        self.status: dict = {}
        self.root_env = {"PATH": SECURE_PATH, "HOME": "/root", "SUDO_USER": caller.owner.pw_name,
                         "LANG": host.environ.get("LANG") or "C.UTF-8"}
        if host.environ.get("TERM"):
            self.root_env["TERM"] = host.environ["TERM"]

    # -- helpers
    def sh(self, cmd: list[str], **kw):
        say("+ " + cmdline(cmd))
        return self.host.runner(cmd, env=self.root_env, **kw)

    def owner(self, args: list[str], **kw):
        return as_user(self.host.runner, [self.host.bin, "deploy", *args], self.caller.owner, self.host.environ,
                       self.caller.repo, self.host.getgrouplist, **kw)

    def save(self) -> None:
        write_journal(self.host.journal, self.journal)

    def mark(self, unit: str, result: str) -> None:
        self.journal["units"][unit]["result"] = result
        pend = set(self.journal["pending"])
        if result in ("restarted", "reloaded", "unchanged", "not installed"):
            pend.discard(unit)
        else:
            pend.add(unit)
        self.journal["pending"] = sorted(pend)
        if result in ("restarted", "reloaded"):
            self.journal["running"][unit] = self.target
        self.save()

    def show(self, units: list[str]) -> dict[str, dict]:
        return systemd_show(self.host.runner, units, ("Id", "LoadState", "ActiveState", "SubState", "MainPID",
                                                      "NRestarts", "InactiveEnterTimestamp"))

    # -- steps
    def start_journal(self) -> None:
        old = read_journal(self.host.journal) or {}
        running = {k: v for k, v in (old.get("running") or {}).items() if isinstance(v, str)}
        live = live_release(self.host.root)
        previous = PRE_DEPLOY if live == "plain" else live
        if previous == self.target and old.get("target") == self.target:
            previous = old.get("previous")
        if live == "plain":
            running = {u["unit"]: PRE_DEPLOY for u in self.plan["units"] if u["installed"]}
        self.journal = {
            "state": "running", "target": self.target, "previous": previous,
            "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "boot": boot_id(), "flip": None,
            "units": {u["unit"]: {"action": u["action"], "kind": u["kind"],
                                  "result": "pending" if u["action"] in ("restart", "reload") else u["action"]}
                      for u in self.plan["units"]},
            "units_from": old.get("units_from") or previous,
            "pending": sorted(u["unit"] for u in self.plan["units"] if u["action"] in ("restart", "reload")),
            "running": running,
            "daemon_code": dict(self.plan.get("daemon_code") or {}),
            "reported_notes": old.get("reported_notes", []),
        }
        say("+ write %s running" % self.host.journal)
        self.save()

    def extract(self) -> None:
        rel = self.host.releases / self.target
        partial = self.host.releases / (".%s.partial" % self.target)
        tar_file = self.host.releases / (".%s.tar" % self.target)
        if self.host.releases.is_symlink() or (self.host.releases.exists() and not self.host.releases.is_dir()):
            raise StepFailed("%s is a link or no folder: the old release stays live" % self.host.releases)
        os.makedirs(self.host.releases, mode=0o755, exist_ok=True)
        if rel.is_symlink() or rel.is_file():
            say("+ rm -f -- %s   # a link or a file where the release folder goes" % rel)
            rel.unlink()
        for leftover in (partial, tar_file):
            if leftover.is_symlink() or leftover.is_file():
                leftover.unlink()
            elif leftover.exists():
                say("+ rm -rf -- %s   # a leftover of an earlier run" % leftover)
                shutil.rmtree(leftover)
        if rel.is_dir() and not rel.is_symlink():
            say("= %s   # complete from an earlier run, reused" % rel)
            return
        say("+ %s > %s   # as %s" % (cmdline([self.host.bin, "deploy", "archive", self.target]), tar_file,
                                     self.caller.owner.pw_name))
        fd = os.open(tar_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                res = self.owner(["archive", self.target], stdout=fh)
            if res.returncode != 0:
                raise StepFailed("the archive of %s failed" % short(self.target))
            check_archive(tar_file)
            os.mkdir(partial, 0o755)
            res = self.sh(["tar", "-x", "--no-same-permissions", "--no-same-owner", "-f", str(tar_file), "-C",
                           str(partial)])
            if res.returncode != 0:
                raise StepFailed("tar failed, %s was not created" % rel)
            check_tree(partial)
            self.compile_code(partial, rel)
            res = self.sh(["chmod", "-R", "go-w", str(partial)])
            if res.returncode != 0:
                raise StepFailed("chmod failed on the new release")
            say("+ mv -T -- %s %s" % (partial, rel))
            os.rename(partial, rel)
        except BaseException:
            if partial.exists():
                shutil.rmtree(partial, ignore_errors=True)
            raise
        finally:
            if tar_file.exists():
                tar_file.unlink()

    def compile_code(self, partial: Path, rel: Path) -> None:
        """The bytecode of the release, written once: nobody but root may write there, so without it every command and
        every hook of a session compiles its modules again (190 against 120 ms a hook call, 2026-12-24). It names the
        final folder. Only speed hangs on it, so a failure is told and the deploy goes on."""
        import compileall

        say("+ compile the code of %s" % short(self.target))
        try:
            done = compileall.compile_dir(str(partial / "awb"), quiet=2, stripdir=str(partial), prependdir=str(rel))
        except Exception:                   # noqa: BLE001 a file system that refuses; the source runs without it
            done = False
        if not done:
            say("# not every module was compiled: the release runs, only slower")

    def wait_build(self) -> None:
        """--wait-build: before anything changes, wait until no task unit is active, at most WAIT_BUILD_TOTAL. A
        task that outlasts it is a failure of the run, which then goes on as without the option."""
        if not self.opts.wait_build:
            return
        say("+ wait until no awb-task-* unit is active, at most %d minutes" % (WAIT_BUILD_TOTAL // 60))
        start = self.host.clock()
        while True:
            self.busy = active_task_units(self.host.runner)
            if self.busy == []:
                return
            if self.host.clock() - start >= WAIT_BUILD_TOTAL:
                say("# %s still runs after %d minutes: the build side stays out of this deploy" % (
                    self.busy[0] if self.busy else "a task unit (the list failed)", WAIT_BUILD_TOTAL // 60))
                self.failed.append("--wait-build")
                return
            self.host.sleep(WAIT_BUILD_POLL)

    def install(self) -> None:
        script = self.host.releases / self.target / "seal" / "setup.sh"
        cmd = [str(script), "--update"] + (["--mirrors", *self.opts.mirrors] if self.opts.mirrors else [])
        # a task unit binds files of the home template: while one runs the build side waits (automation review A1).
        # The list is the plan's (or the wait's); a task that starts after it keeps its files through the swap of
        # build_template in setup.sh
        tasks = self.busy
        held = tasks != []
        if held:
            try:
                knows = "--no-build)" in script.read_text(encoding="utf-8", errors="replace")
            except OSError:
                knows = False
            if not knows:
                raise StepFailed("%s runs and the setup.sh of %s cannot leave the build side out: the old release "
                                 "stays live; deploy after the task or with --wait-build"
                                 % (tasks[0] if tasks else "a task unit", short(self.target)))
            cmd.append("--no-build")
            say("# %s: the build side (the home template and the rest of the build root) is left out" % (
                "%s runs" % tasks[0] if tasks else "the task units could not be listed"))
        self.journal["flip"] = monotonic_us()
        self.save()
        res = self.sh(cmd)
        if res.returncode != 0:
            raise StepFailed("setup.sh --update failed: the old release stays live")
        self.journal["units_from"] = self.target
        self.journal["build"] = "pending" if held else "done"
        self.save()
        pending = self.host.root / BUILD_PENDING
        if held:
            say("+ write %s   # the next deploy or the build runner's next start applies it" % pending)
            write_build_pending(self.host.root, self.target)
            self.build_held = True
        elif pending.is_symlink() or pending.exists():
            say("+ rm -f -- %s   # the build side is applied" % pending)
            pending.unlink()

    def main_pid(self, unit: str) -> str:
        return self.show([unit])[unit].get("MainPID", "0")

    def daemons(self) -> None:
        for kind in DAEMON_ORDER:
            for u in self.plan["units"]:
                if u["kind"] != kind or u["action"] not in ("restart", "reload"):
                    continue
                if u["action"] == "reload":
                    before = self.main_pid(u["unit"])
                    res = self.sh(["systemctl", "reload", u["unit"]])
                    if res.returncode == 0:
                        self.mark(u["unit"], "reloaded")
                        continue
                    if self.main_pid(u["unit"]) != before:
                        say("# %s answered a failure but its main process changed: the hand-over happened"
                            % u["unit"])
                        self.mark(u["unit"], "reloaded")
                        continue
                    self.mark(u["unit"], "failed")
                    self.flip_back()
                    raise StepFailed("the reload of %s failed and the old daemon still serves: the code and the "
                                     "units of %s are back" % (u["unit"], short(self.journal["previous"])))
                res = self.sh(["systemctl", "restart", u["unit"]])
                self.restarted_at = self.host.clock()
                self.mark(u["unit"], "restarted" if res.returncode == 0 else "failed")
                if res.returncode != 0:
                    self.failed.append(u["unit"])

    def build_wanted(self) -> None:
        """restart-wanted for a build runner whose restart the plan deferred: written without following a link,
        given to the owner, who runs the runner and removes it. A missing runs folder is a note, never a failure. A
        build side left out wants it too: the runner's next start applies it."""
        if not (self.plan.get("build_restart_wanted") or self.build_held):
            return
        path = restart_wanted_path(self.host)
        say("+ write %s   # the build runner exits between two tasks" % path)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError as err:
            say("# %s was not written (%s): restart the build runner by hand after its task" % (path, err.strerror))
            return
        try:
            os.write(fd, ("%s\n" % self.target).encode("ascii"))
            if self.host.geteuid() == 0:
                os.fchown(fd, self.caller.owner.pw_uid, self.caller.owner.pw_gid)
        finally:
            os.close(fd)

    def flip_back(self) -> None:
        prev = self.journal.get("previous")
        if not prev:
            say("# no earlier release to go back to")
            return
        script = self.host.releases / prev / "seal" / "setup.sh"
        self.sh([str(script), "--update", "--units-only"])
        flip(self.host.root, prev)
        self.journal["units_from"] = prev
        self.journal["target"] = prev
        self.journal["previous"] = self.target
        self.save()

    def services(self) -> None:
        acting = [u for u in self.plan["units"] if u["action"] in ("restart", "reload")]
        services = [u for u in acting if u["kind"] == "service"]
        web = [u for u in acting if u["kind"] == "web"]
        script = self.host.releases / self.target / "seal" / "web" / "install.sh"
        try:
            named = install_sh_units(script.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            named = set()
        by_script, by_systemctl = split_services(self.plan["web"], services, web, named)
        if by_script:
            res = self.sh([str(script), "--only"] + [u["unit"] for u in by_script])
            self.restarted_at = self.host.clock()
            for u in by_script:
                self.mark(u["unit"], "restarted" if res.returncode == 0 else "failed")
        if by_systemctl:
            res = self.sh(["systemctl", "restart", *[u["unit"] for u in by_systemctl]])
            self.restarted_at = self.host.clock()
            for u in by_systemctl:
                self.mark(u["unit"], "restarted" if res.returncode == 0 else "failed")

    def wait(self) -> None:
        acting = [u["unit"] for u in self.plan["units"]
                  if self.journal["units"][u["unit"]]["result"] in ("restarted", "reloaded")]
        socket_services = {u[:-len(".socket")] + ".service" for u in acting if u.endswith(".socket")}
        socket_services |= set(self.plan.get("activated", []))
        watch = [u for u in acting if u not in socket_services]
        if not watch:
            return
        say("+ wait until active: %s" % " ".join(watch))
        start = self.host.clock()
        seen: dict[str, tuple[str, float]] = {}
        done: set[str] = set()
        self.nrestarts: dict[str, str] = {}
        while True:
            left = [u for u in watch if u not in done]
            if not left:
                break
            info = self.show(left)
            now = self.host.clock()
            for u in left:
                i = info.get(u, {})
                if i.get("NRestarts"):          # a socket unit has no NRestarts: nothing to compare later
                    self.nrestarts.setdefault(u, i["NRestarts"])
                pid = i.get("MainPID", "0")
                if i.get("ActiveState") != "active":
                    seen.pop(u, None)
                    continue
                if u.endswith(".socket"):
                    done.add(u)
                    continue
                if u not in seen or seen[u][0] != pid:
                    seen[u] = (pid, now)
                elif now - seen[u][1] >= WAIT_HOLD:
                    done.add(u)
            if now - start >= WAIT_TOTAL:
                break
            if len(done) < len(watch):
                self.host.sleep(0.5)
        for u in watch:
            if u not in done:
                say("# %s did not come back: journalctl -u %s" % (u, u))
                self.mark(u, "failed")
                self.failed.append(u)

    def unlock(self) -> None:
        units = self.journal["units"]
        need = any(units[u["unit"]]["result"] == "restarted" and u["kind"] in DAEMON_ORDER
                   for u in self.plan["units"]) or any(
            self.plan["daemons"].get(k, {}).get("state") == "locked" for k in DAEMON_ORDER)
        if need:
            say("+ %s   # as %s" % (cmdline([self.host.bin, "deploy", "unlock"]), self.caller.owner.pw_name))
            res = self.owner(["unlock"])
            if res.returncode != 0:
                self.failed.append("unlock")

    def read_status(self) -> None:
        units = self.journal["units"]
        probes = []
        for unit, path in self.plan["probes"].items():
            service = unit[:-len(".socket")] + ".service"
            if "restarted" in (units.get(unit, {}).get("result"), units.get(service, {}).get("result")) \
                    and path not in probes:
                probes += ["--probe", path]
        say("+ %s   # as %s" % (cmdline([self.host.bin, "deploy", "status", "--json"] + probes),
                                self.caller.owner.pw_name))
        res = self.owner(["status", "--json"] + probes, capture_output=True, text=True)
        try:
            self.status = validate_status(json.loads(res.stdout or "{}"))
        except (ValueError, Refused):
            self.status = {}
            say("# the states of the daemons could not be read")
        for path, ok in (self.status.get("probes") or {}).items():
            if not ok:
                for unit in sorted(u for u, p in self.plan["probes"].items() if p == path):
                    say("# %s gave no answer on %s: journalctl -u %s" % (unit, path, unit[:-7] + ".service"))
                    self.mark(unit, "failed")
                    self.failed.append(unit)

    def sync(self) -> None:
        if not self.plan["sync"]:
            return
        work = self.caller.work
        if work is None:
            say("# no work user on this host: awb projects sync skipped")
            return
        say("+ %s   # as %s, %s changed" % (cmdline([self.host.bin, "projects", "sync"]), work.pw_name,
                                             self.plan["sync_reason"]))
        res = as_user(self.host.runner, [self.host.bin, "projects", "sync"], work, self.host.environ, work.pw_dir,
                      self.host.getgrouplist)
        if res.returncode != 0:
            self.failed.append("projects sync")

    def final_check(self) -> None:
        if self.restarted_at is None:
            return
        rest = FINAL_AFTER - (self.host.clock() - self.restarted_at)
        if rest > 0:
            self.host.sleep(rest)
        watch = [u for u, e in self.journal["units"].items() if e["result"] in ("restarted", "reloaded")
                 and not (u.endswith(".service") and u[:-8] + ".socket" in self.journal["units"])]
        info = self.show(watch)
        for u in watch:
            i = info.get(u, {})
            before = getattr(self, "nrestarts", {}).get(u)
            restarts = i.get("NRestarts")         # none for a socket unit: it has no such property
            if i.get("ActiveState") != "active" or (before is not None and restarts not in (None, "", before)):
                say("# %s is %s after the restart: journalctl -u %s" % (u, i.get("ActiveState") or "gone", u))
                self.mark(u, "failed")
                self.failed.append(u)

    def close_asks(self) -> None:
        """The development asks a commit of this release names (plan `asks`) close as the work user with `awb dev close
        --release TARGET HANDLE...`, which writes the note "live in release X" into each asking project (Q-0007).
        Only after a deploy that ended well; a failure is one line and never fails the deploy."""
        handles = self.plan.get("asks") or []
        if not handles or not self.journal.get("notes_ready"):
            return
        work = self.caller.work
        if work is None:
            say("# no work user on this host: the development asks stay open")
            return
        cmd = [self.host.bin, "dev", "close", "--release", self.target, *handles]
        say("+ %s   # as %s, the asks a released commit names" % (cmdline(cmd), work.pw_name))
        try:
            res = as_user(self.host.runner, cmd, work, self.host.environ, work.pw_dir, self.host.getgrouplist,
                          capture_output=True, text=True, timeout=120)
            out, code = res.stdout or "", res.returncode
        except (OSError, subprocess.TimeoutExpired):
            out, code = "", 1
        self.note_lines.extend(printable(line, 300) for line in str(out).splitlines() if line.strip())
        if code != 0:
            say("# awb dev close failed for some asks: they stay open, awb owner status lists them")

    def dry_failed(self) -> None:
        """A deploy that ended well and changed the intake, the readers or the rules (plan `dry_failed`) wishes the
        dry run of failed imports as the owner (`awb import --dry-failed --want TARGET`, awb/dryfailed.py); the
        timer awb-import-auto runs it within minutes. One line; a failure never fails the deploy."""
        if not self.plan.get("dry_failed") or not self.journal.get("notes_ready"):
            return
        cmd = [self.host.bin, "import", "--dry-failed", "--want", self.target]
        say("+ %s   # as %s, the intake changed" % (cmdline(cmd), self.caller.owner.pw_name))
        try:
            res = as_user(self.host.runner, cmd, self.caller.owner, self.host.environ, self.caller.repo,
                          self.host.getgrouplist, capture_output=True, text=True, timeout=60)
            code = res.returncode
        except (OSError, subprocess.TimeoutExpired):
            code = 1
        if code != 0:
            say("# the dry run of failed imports was not wished: awb import --dry-failed as the owner runs it")

    def page(self) -> None:
        """The console page of the release goes live when its bytes differ from the live page, through the checks
        (as the owner) and the backup of `awb web publish FILE`, run as `awb web publish --release-page` in a process
        of its own. One line; a refusal never fails the deploy."""
        root = page_web_root(self.host)
        page = self.host.releases / self.target / PAGE
        if not root.is_dir():
            say("# page skipped (no %s on this host)" % root)
            return
        try:
            data = page.read_bytes()
        except FileNotFoundError:
            say("# page refused (the page file is missing, the live page stays)")
            return
        except OSError:
            say("# page refused (the publish failed on the host, the live page stays)")
            return
        try:
            same = (root / "index.html").read_bytes() == data
        except OSError:
            same = False
        if same:
            say("# page unchanged")
            return
        cmd = [self.host.bin, "web", "publish", "--release-page", str(page), "--label", "deploy-" + short(self.target)]
        if self.host.web_root is not None:
            cmd += ["--root", str(root)]
        try:
            res = self.host.runner(cmd, env=dict(self.host.environ, SUDO_USER=self.caller.owner.pw_name),
                                   capture_output=True, timeout=180)
            lines = (res.stdout or b"").decode("utf-8", "replace").strip().splitlines()
            ok = res.returncode == 0 and bool(lines) and lines[-1].startswith("page ")
        except (OSError, subprocess.TimeoutExpired):
            ok, lines = False, []
        say("# " + (lines[-1] if ok else "page refused (the page step failed on the host, the live page stays)"))

    def finish(self) -> int:
        from awb import devnote, projects

        self.journal["state"] = "done"
        self.journal["notes_ready"] = (not self.journal["pending"] and not self.failed
                                       and self.journal["target"] == self.target)
        self.journal["commits"] = self.plan.get("commits", [self.target]) if self.journal["notes_ready"] else []
        shared = self.caller.conf.get("shared") or str(Path(self.caller.owner.pw_dir) / "tcp-shared")
        p = config.paths(shared=shared)
        commits = projects.note_commits(self.journal)
        reported = self.journal.get("reported_notes")
        reported = [n for n in reported if isinstance(n, str)] if isinstance(reported, list) else []
        for note in projects.held_notes(p):
            if note["after"] in commits and note["file"] not in reported:
                self.note_lines.append("%s: released note %s/%s after %s" % (
                    note["project"], devnote.FOLDER, note["file"], note["after"]))
                reported.append(note["file"])
        self.journal["reported_notes"] = reported
        self.journal["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        for kind in DAEMON_ORDER:
            r = (self.status.get(kind) or {}).get("release")
            if r:
                self.journal.setdefault("daemons", {})[kind] = r
        self.save()
        line = "%s target=%s previous=%s result=%s pending=%s\n" % (
            self.journal["finished"], self.target, self.journal.get("previous") or "none",
            "ok" if not self.journal["pending"] and not self.failed else "failed",
            ",".join(self.journal["pending"]) or "none")
        log = self.host.root / LOG_NAME
        try:
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                         0o644)
        except OSError:
            fd = None
        if fd is not None and not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            fd = None
        if fd is None:
            say("# %s is a link or no file: the line of this run is not logged" % log)
        else:
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line)
        if not self.journal["pending"] and not self.failed:
            keep = {self.target, self.journal.get("previous")} | set(self.plan["keep"]) | set(
                self.journal["running"].values()) | {(self.status.get(k) or {}).get("release") for k in DAEMON_ORDER}
            keep.add((read_runner_state(runner_state_path(self.host)) or {}).get("release"))
            retain(self.host.releases, keep | left_lately(self.host.releases, self.journal.get("previous"),
                                                          time.time()))
            return 0
        return 1


def flip(root: Path, release: str) -> None:
    """src -> releases/<release> in one exchange (renameat2 RENAME_EXCHANGE), the way setup.sh does it."""
    import ctypes

    nxt, src = root / "src.next", root / "src"
    if nxt.is_symlink() or nxt.is_file():
        nxt.unlink()
    elif nxt.exists():
        say("+ rm -rf -- %s   # a leftover that is no link" % nxt)
        shutil.rmtree(nxt)
    say("+ ln -sfn releases/%s %s" % (release, nxt))
    os.symlink("releases/%s" % release, nxt)
    say("+ exchange %s %s   # renameat2 RENAME_EXCHANGE, one call" % (nxt, src))
    if src.exists() or src.is_symlink():
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.renameat2(-100, os.fsencode(str(nxt)), -100, os.fsencode(str(src)), 2) != 0:
            raise StepFailed("the exchange failed (%s)" % os.strerror(ctypes.get_errno()))
        if nxt.is_symlink():
            nxt.unlink()
    else:
        os.rename(nxt, src)


KEEP_LEFT = 48 * 3600


def left_lately(releases: Path, previous: str | None, now: float) -> set[str]:
    """The releases that went out of service in the last KEEP_LEFT seconds. A process imports its lazy modules from the
    release it started on, and no list names every one of them: the second deploy of 2026-12-14 removed the release
    under the build runner (B-141 broke at its last step) and under an `awb build wait`. The deploy that replaces a
    release (`previous`) notes the time in LEFT next to the folder of the releases; a broken note counts as none."""
    if not releases.is_dir():
        return set()
    path = releases.parent / "LEFT"
    try:
        noted = json.loads(path.read_text(encoding="utf-8"))
        left = {k: float(v) for k, v in noted.items() if now - float(v) < KEEP_LEFT}
    except (OSError, ValueError, TypeError, AttributeError):
        left = {}
    if previous and (releases / previous).is_dir():
        left[previous] = now
    nxt = releases.parent / "LEFT.next"
    nxt.write_text(json.dumps(left, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(nxt, 0o644)
    os.replace(nxt, path)
    return set(left)


def retain(releases: Path, keep: set) -> list[str]:
    """Remove every release folder but those in `keep`; returns what was removed."""
    removed = []
    if not releases.is_dir():
        return removed
    for p in sorted(releases.iterdir()):
        if p.name.startswith(".") or p.name in keep or p.is_symlink() or not p.is_dir():
            continue
        if not (COMMIT_RE.match(p.name) or p.name == PRE_DEPLOY):
            continue
        say("+ rm -rf -- %s   # an old release no daemon reports" % p)
        shutil.rmtree(p)
        removed.append(p.name)
    return removed


def check_archive(path: Path) -> None:
    """The archive of the owner child may hold folders, regular files and links only, no mode bit above 0o777, no
    absolute or climbing name and no entry under a link."""
    try:
        _check_archive(path)
    except tarfile.TarError:
        raise StepFailed("the archive is no readable tar archive") from None


def _check_archive(path: Path) -> None:
    links: set[str] = set()
    with tarfile.open(path, "r:") as tf:
        for m in tf:
            name = m.name.rstrip("/")
            parts = name.split("/")
            if name.startswith("/") or ".." in parts or not name:
                raise StepFailed("the archive holds a name outside the release")
            if not (m.isfile() or m.isdir() or m.issym()):
                raise StepFailed("the archive holds an entry that is not a file, a folder or a link")
            if m.mode & 0o7000:
                raise StepFailed("the archive holds an entry with a setuid, setgid or sticky bit")
            if any("/".join(parts[:i]) in links for i in range(1, len(parts))):
                raise StepFailed("the archive holds an entry under a link")
            if m.issym():
                target = os.path.normpath(os.path.join(os.path.dirname(name), m.linkname))
                if m.linkname.startswith("/") or target.startswith(".."):
                    raise StepFailed("the archive holds a link out of the release")
                links.add(name)


def check_tree(folder: Path) -> None:
    """Every entry of the extracted release is a folder, a regular file or a link that resolves inside it: the
    archive check reads each link's text alone, so a link through another link (`s -> d/..`, `l -> s/..`) is
    resolved here."""
    top = os.path.realpath(folder)
    for dirpath, dirnames, filenames in os.walk(folder):
        for n in dirnames + filenames:
            full = os.path.join(dirpath, n)
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode) and not _under(os.path.realpath(full), top):
                raise StepFailed("the extracted release holds a link out of the release")
            if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                raise StepFailed("the extracted release holds a special file")
            if st.st_mode & 0o7000:
                raise StepFailed("the extracted release holds a setuid, setgid or sticky bit")


def validate_status(data) -> dict:
    """What the status child hands root, reduced to fixed words, commit ids, counts and alias names."""
    if not isinstance(data, dict):
        raise Refused("status")
    out: dict = {}
    for kind in DAEMON_ORDER:
        d = data.get(kind)
        if not isinstance(d, dict):
            continue
        state = d.get("state") if d.get("state") in STATES else "unknown"
        since = d.get("since") if isinstance(d.get("since"), str) and SINCE_RE.match(d["since"]) else None
        release = _release_word(d.get("release"))
        codes = d.get("codes") if isinstance(d.get("codes"), int) else None
        aliases = [a for a in d.get("aliases") or [] if isinstance(a, str) and ALIAS_RE.match(a)]
        out[kind] = {"state": state, "since": since, "release": release, "codes": codes, "aliases": aliases}
    probes = data.get("probes")
    if isinstance(probes, dict):
        out["probes"] = {k: bool(v) for k, v in probes.items() if isinstance(k, str) and k.startswith("/run/")}
    return out


def status_lines(journal: dict, status: dict, show: dict[str, dict]) -> list[str]:
    """The status lines: three states per daemon and the split between a daemon and the code named."""
    lines = []
    target = journal.get("target")
    units = journal.get("units") or {}
    for kind in DAEMON_ORDER:
        unit = next((u for u, e in units.items() if e.get("kind") == kind), None)
        d = status.get(kind) or {}
        state = d.get("state", "unknown")
        if state == "down" or (unit and show.get(unit, {}).get("ActiveState") not in (None, "active")):
            since = (show.get(unit) or {}).get("InactiveEnterTimestamp") if unit else None
            text = "down since %s" % (since or "unknown")
        elif state == "locked":
            text = "locked since %s" % (d.get("since") or "unknown")
        elif kind == "vault":
            text = state + (", %d codes" % d["codes"] if isinstance(d.get("codes"), int) else "")
        else:
            text = (", ".join(d.get("aliases") or []) or "no keys") if state == "unlocked" else state
        release = d.get("release") or ((journal.get("running") or {}).get(unit) if unit else None)
        if release:
            text += ", release %s" % short(release)
        code = (journal.get("daemon_code") or {}).get(unit) if unit else None
        if release and target and release != target and unit and isinstance(code, dict) \
                and code.get("release") == release and code.get("code") == "unchanged":
            text += " (its code unchanged since)"
        elif release and target and release != target and unit:
            text += "; code and units: release %s; next: sudo awb deploy --only %s" % (short(target), unit)
        elif unit and unit in (journal.get("pending") or []):
            text += "; pending, next: sudo awb deploy"
        lines.append("%s: %s" % (kind, text))
    if journal.get("units_from") and journal.get("units_from") != target:
        lines.append("units from %s, code from %s" % (short(journal["units_from"]), short(target)))
    pend = journal.get("pending") or []
    lines.append("pending: %s" % (" ".join(pend) if pend else "none"))
    return lines


# --------------------------------------------------------------------------- the owner side


def owner_archive(commit: str, repo: Path, runner: Callable = subprocess.run) -> int:
    """`git archive COMMIT` to standard output, as the owner."""
    if not COMMIT_RE.match(commit):
        print("awb deploy archive: a commit id of 40 hex characters", file=sys.stderr)
        return 2
    sys.stdout.flush()
    return runner(["git", "-C", str(repo), "archive", "--format=tar", commit], stdout=sys.stdout.buffer).returncode


def owner_unlock(tries: int = UNLOCK_TRIES) -> int:
    """After a restart: the vault passphrase (getpass on /dev/tty, three tries) and the keys from the password
    store, as the owner. Each only when its daemon answers locked."""
    import getpass

    from awb import vault

    keys = owner_keys()
    rc = 0
    try:
        state = vault.admin_call("status").get("state")
    except vault.VaultError:
        state = "down"
    if state == "locked":
        for n in range(tries):
            try:
                pw = getpass.getpass("vault passphrase: ")
            except (EOFError, KeyboardInterrupt):
                print("awb deploy: no passphrase, the vault stays locked", file=sys.stderr)
                rc = 1
                break
            try:
                vault.admin_call("unlock", passphrase=pw)
                print("vault unlocked")
                break
            except vault.VaultError as err:
                print("awb deploy: %s" % err, file=sys.stderr)
            finally:
                pw = None
        else:
            print("awb deploy: three wrong tries, the vault stays locked: awb vault unlock", file=sys.stderr)
            rc = 1
    try:
        answer = keys.request(keys.admin_socket(), {"op": "status"}, timeout=10)
        if answer.get("ok") and not answer.get("tenants"):
            summary = keys.unlock()
            print("keys: %s" % (", ".join(sorted(summary)) or "none"))
    except keys.KeysError as err:
        print("awb deploy: keys: %s" % err, file=sys.stderr)
        rc = 1
    return rc


def owner_probe(path: str, timeout: float = 10.0) -> bool:
    """One GET on a socket of the web side: any HTTP answer proves the new code imported and bound."""
    import socket

    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(path)
        s.sendall(("GET %s HTTP/1.0\r\nHost: localhost\r\n\r\n" % PROBE_PATH).encode("ascii"))
        return s.recv(16).startswith(b"HTTP/")
    except OSError:
        return False
    finally:
        s.close()


def owner_status_json(probes: list[str]) -> dict:
    out = owner_daemon_states()
    out["probes"] = {p: owner_probe(p) for p in probes}
    return out


def owner_status(host: Host) -> int:
    """`awb deploy status`: the journal, the release each daemon reports and the split."""
    j = read_journal(host.journal)
    live = live_release(host.root)
    if j is None:
        print("no journal: %s" % ("the plain folder of before T1 is live" if live == "plain" else
                                  "nothing was deployed with awb deploy yet"))
        j = {"units": {}}
    else:
        print("journal: %s, target %s, previous %s, started %s%s" % (
            j.get("state"), short(j.get("target")), short(j.get("previous")), j.get("started"),
            ", finished %s" % j["finished"] if j.get("finished") else ""))
        if live != j.get("target"):
            print("live code: release %s, the journal names %s: run sudo awb deploy" % (short(live),
                                                                                     short(j.get("target"))))
        for u, e in sorted((j.get("units") or {}).items()):
            print("  %-28s %-14s %s" % (u, e.get("action"), e.get("result")))
    units = [u for u, e in (j.get("units") or {}).items() if e.get("kind") in DAEMON_ORDER]
    for line in status_lines(j, validate_status(owner_daemon_states()), systemd_show(host.runner, units)):
        print(line)
    print(build_pending_line(host.root) or "build side: nothing pending")
    try:
        flipped = os.lstat(host.root / "src").st_mtime
    except OSError:
        flipped = None
    line, stale = build_runner_line(read_runner_state(runner_state_path(host)), live, flipped, time.time())
    print(line)
    from awb import egress
    for line in egress.status_lines():
        print(line)
    return 1 if stale else 0


def _owner_main(argv: list[str], host: Host, opts: Options | None = None) -> int:
    """The hidden subcommands and the dry run without root. They never run as root."""
    if host.geteuid() == 0:
        print("awb deploy: %s runs as the owner, never as root" % (argv[0] if argv else "this"), file=sys.stderr)
        return 2
    repo = Path(os.path.realpath(host.cwd or os.getcwd()))
    cmd = argv[0]
    try:
        if cmd == "plan":
            o = opts or _parse_plan_args(argv[1:])
            print(json.dumps(owner_gated_plan(o, _repo_root(repo), host), sort_keys=True))
            return 0
        if cmd == "dry-run":
            o = opts or Options(dry_run=True)
            plan = owner_gated_plan(o, _repo_root(repo), host, show=True)
            allowed = set(templates(_SealTree(Path(os.path.realpath(host.module_file)).parents[1])))
            plan = validate_plan(plan, allowed or {u["unit"] for u in plan["units"]})
            for line in plan_lines(plan, True):
                say(line)
            me = pwd.getpwuid(os.getuid()).pw_name
            for line in program_lines(plan, o, host, me, config.work_user() or "the work user"):
                say(line)
            say("# dry run done, nothing was changed")
            return 0
        if cmd == "archive":
            if len(argv) != 2:
                return 2
            return owner_archive(argv[1], _repo_root(repo))
        if cmd == "unlock":
            return owner_unlock()
        if cmd == "status":
            if "--json" in argv:
                probes = [argv[i + 1] for i, a in enumerate(argv) if a == "--probe" and i + 1 < len(argv)]
                print(json.dumps(owner_status_json([p for p in probes if probe_ok(p)])))
                return 0
            return owner_status(host)
    except Refused as err:
        print("awb deploy: %s" % err, file=sys.stderr)
        return 2
    return 2


def _repo_root(path: Path) -> Path:
    p = path
    while not (p / ".git").exists():
        if p.parent == p:
            raise Refused("the working folder is not a git work tree")
        p = p.parent
    return p


# --------------------------------------------------------------------------- command line


def _parser():
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb deploy", description="Bring a commit of the repository live: sudo awb deploy.")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and every step, run none")
    ap.add_argument("--all", action="store_true", help="restart every installed unit")
    ap.add_argument("--only", nargs="+", metavar="UNIT", default=[], help="these units only, also when unchanged")
    ap.add_argument("--restart", action="store_true", help="restart the two daemons instead of a reload")
    ap.add_argument("--to", metavar="COMMIT", help="deploy this commit instead of HEAD")
    ap.add_argument("--rollback", action="store_true", help="deploy the release that was live before this one")
    ap.add_argument("--task", metavar="ID", help="deploy the green commit of a build task (fetches main.git first)")
    ap.add_argument("--mirrors", nargs="+", metavar="DIR", default=[], help="passed to setup.sh --update")
    ap.add_argument("--wait-build", action="store_true",
                    help="wait (at most 60 minutes) until no build task unit runs, so the build side comes along")
    ap.add_argument("--force", action="store_true",
                    help="deploy although a winlab transfer runs (it is cut off)")
    return ap


def _parse_plan_args(argv: list[str]) -> Options:
    ap = _parser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    return Options(a.dry_run, a.all, a.only, a.restart, a.to, a.rollback, a.mirrors, a.task, a.wait_build, a.force)


def _plan_argv(opts: Options) -> list[str]:
    out = ["plan", "--json"]
    if opts.all:
        out.append("--all")
    if opts.only:
        out += ["--only", *opts.only]
    if opts.restart:
        out.append("--restart")
    if opts.to:
        out += ["--to", opts.to]
    if opts.rollback:
        out.append("--rollback")
    if opts.task:
        out += ["--task", opts.task]
        if opts.dry_run:
            out.append("--dry-run")      # the owner child fetches but does not fast-forward
    return out


def deploy_board(caller: Caller) -> Path | None:
    """The board folder of the events file (awb/events.py, Q-0014): `<shared>/build` of the host file's `shared`;
    None on a host whose paths.conf names no shared side (a plain host, the tests), where the deploy writes no
    event."""
    shared = caller.conf.get("shared")
    return Path(shared) / "build" if shared else None


def pid_alive(pid: int) -> bool:
    """True when a process with this id exists (a process of another user answers EPERM and counts)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def open_transfers(board: Path, host: Host) -> list[tuple[str, str | None, str, bool]]:
    """The winlab transfers of the last TRANSFER_HOURS hours that have no end (events kind `transfer`, id
    MACHINE@PID, awb/winlabsession.py): (id, project, HH:MM local start, its pid lives), oldest first. An id of
    another shape has no pid to ask: it counts as dead."""
    now = host.wall() if host.wall else dt.datetime.now(dt.timezone.utc)
    alive = host.pid_alive or pid_alive
    out = []
    for item in events.running_now(events.read(board), now):
        if item["kind"] != "transfer":
            continue
        began = events._parse(item["since"])
        if now - began > dt.timedelta(hours=TRANSFER_HOURS):
            continue
        pid = item["id"].rpartition("@")[2]
        lives = pid.isdigit() and alive(int(pid))
        out.append((item["id"], item["project"], began.astimezone().strftime("%H:%M"), lives))
    return out


def transfer_hold(board: Path | None, host: Host, force: bool) -> None:
    """B-105: a deploy restarts the units and replaces the installed tree under a running `awb winlab get` or `put`
    (a deploy killed a 7.86 GB get on 2026-11-25). It refuses while a transfer of the last TRANSFER_HOURS hours has
    no end and its process lives; `--force` goes on and says so. A transfer whose process is gone is stale (it died
    without its end): the deploy goes on and says so. Nothing is written."""
    if board is None:
        return
    for eid, project, hm, lives in open_transfers(board, host):
        who = project or eid.partition("@")[0]
        if not lives:
            say("# the winlab transfer for %s since %s is stale (its process is gone): the deploy goes on" % (who, hm))
        elif force:
            say("# a winlab transfer runs for %s since %s: --force deploys anyway, the transfer is cut off" % (who, hm))
        else:
            raise Refused("a winlab transfer runs for %s since %s; deploy after it ends or with --force" % (who, hm))


def root_deploy(opts: Options, host: Host) -> int:
    caller = entry_checks(host)
    lock = take_lock(host.run_dir)
    try:
        if not opts.dry_run:
            transfer_hold(deploy_board(caller), host, opts.force)
        res = as_user(host.runner, [host.bin, "deploy", *_plan_argv(opts)], caller.owner, host.environ, caller.repo,
                      host.getgrouplist, capture_output=True, text=True)
        if res.returncode != 0:
            if res.stderr:
                sys.stderr.write(printable(res.stderr))
            raise Refused("the plan was refused, nothing was changed")
        try:
            plan = json.loads(res.stdout)
        except ValueError:
            raise Refused("the plan does not validate (not JSON): a bug, nothing was changed") from None
        allowed = set(templates(_SealTree(Path(os.path.realpath(host.module_file)).parents[1])))
        plan = validate_plan(plan, allowed)
        for line in plan_lines(plan, opts.dry_run):
            say(line)
        work_name = caller.work.pw_name if caller.work else "the work user"
        if opts.dry_run:
            for line in program_lines(plan, opts, host, caller.owner.pw_name, work_name):
                say(line)
            say("# dry run done, nothing was changed")
            return 0
        if any(u["action"] == "reload" for u in plan["units"]) and vault_busy(caller.conf.get("vault")):
            raise Refused("an intake holds the vault, deploy later")
        run = Run(host, caller, plan, opts)
        code = 1
        board = deploy_board(caller)
        try:
            run.wait_build()
            if opts.wait_build:
                # C-11: the wait may last up to an hour; a transfer that started meanwhile holds the deploy too
                transfer_hold(board, host, opts.force)
            run.start_journal()
            if board is not None:
                events.start("deploy", short(run.target), history=True, board=board, create=False)
            run.extract()
            run.install()
            run.daemons()
            run.services()
            run.build_wanted()
            run.wait()
            run.unlock()
            run.read_status()
            run.sync()
            run.final_check()
            run.page()
            code = run.finish()
            run.close_asks()
            run.dry_failed()
        except (StepFailed, OSError) as err:
            # an OSError names its errno only: its message can carry a path of the release or the owner's copy
            if isinstance(err, StepFailed):
                say("# awb deploy: %s" % err)
            else:
                say("# awb deploy: a step failed (%s): the journal keeps what is pending"
                    % (os.strerror(err.errno) if err.errno else type(err).__name__))
            try:
                run.save()
            except OSError:
                pass
            if run.journal and not run.status:
                run.read_status()
            code = 1
        finally:
            if run.journal and board is not None:
                events.end("deploy", short(run.target), "ok" if code == 0 else "red", board=board, create=False)
            if run.journal:
                for line in status_lines(run.journal, run.status, run.show(
                        [u for u, e in run.journal.get("units", {}).items() if e.get("kind") in DAEMON_ORDER])):
                    say(line)
                line = build_pending_line(host.root)
                if line:
                    say(line)
        if run.failed:
            say("# failed: %s" % " ".join(sorted(set(run.failed))))
        for line in run.note_lines:
            say(line)
        return code
    finally:
        os.close(lock)


def main(argv: list[str] | None = None, *, root: Path = OPT, etc: Path = Path("/etc"), run_dir: Path = Path("/run"),
         runner: Callable = subprocess.run, geteuid: Callable = os.geteuid, **more) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    host = Host(root=Path(root), etc=Path(etc), run_dir=Path(run_dir), runner=runner, geteuid=geteuid, **more)
    if config.is_work_user():
        print("awb deploy: the work user cannot deploy", file=sys.stderr)
        return 2
    if argv and argv[0] in ("plan", "archive", "unlock", "status"):
        return _owner_main(argv, host)
    try:
        a = _parser().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    opts = Options(a.dry_run, a.all, a.only, a.restart, a.to, a.rollback, a.mirrors, a.task, a.wait_build, a.force)
    if sum(bool(x) for x in (opts.rollback, opts.to, opts.task)) > 1:
        print("awb deploy: --rollback, --to and --task exclude each other", file=sys.stderr)
        return 2
    try:
        if host.geteuid() != 0:
            if opts.dry_run:
                return _owner_main(["dry-run"], host, opts)
            raise Refused("run it with sudo: sudo awb deploy (awb deploy --dry-run works without)")
        return root_deploy(opts, host)
    except Refused as err:
        print("awb deploy: %s" % err, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("awb deploy: interrupted; the journal keeps what is pending, run sudo awb deploy again",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
