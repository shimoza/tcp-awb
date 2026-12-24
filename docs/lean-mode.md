# Lean mode

The Workbench on a small subscription: few tokens per session, small models by default and no job that uses the
login unseen. One switch, off by default. The code is `awb/contextlean.py`.

## The switch

```bash
awb context lean                 # the switch, the client settings, what each job used this week
awb context lean week --json     # the week's counts
sudo awb context lean on         # lean = on in the host file, the client settings installed
sudo awb context lean off        # lean = off, the client settings removed
```

The switch is the line `lean = on` of the host file (`/etc/awb/paths.conf`). `seal/setup.sh` keeps a line it does
not name, so a deploy does not lose it. `awb owner status` carries one line (`lean mode: on, new sessions start on
sonnet; this week: side 2 of 6 starts, ...`) and the console shows a tile and the caps in the Budget view.

## What changes while it is on

| part | off | on |
|---|---|---|
| model of a new session | the client's default (the largest model of the plan) | sonnet (`model` of the client settings); `/model` still switches |
| model of subagents | the session's model | sonnet (`CLAUDE_CODE_SUBAGENT_MODEL`) |
| context window | up to 1M tokens, a project session compacts near 200 thousand (`CLAUDE_CODE_AUTO_COMPACT_WINDOW` 235 thousand in its client settings; the client compacts 33 thousand before the window) | 200 thousand (`CLAUDE_CODE_DISABLE_1M_CONTEXT`), compaction at 150 thousand (`CLAUDE_CODE_AUTO_COMPACT_WINDOW`) |
| `awb side start` | the model the session names, sonnet without one | opus and fable only with `--heavy`, which a session passes on the owner's word; 6 starts a week |
| lesson cards (`awb lessons distill`) | a haiku side session whenever a digest is due | the same, 3 starts a week |
| `awb anon crosscheck` on the login | 200000 tokens a run, every night | the same model, 400000 tokens a week over all runs; a run without room does not start and says so |
| block of the knowledge base in a prompt | every close fact again when one of them is new | a fact line the session saw before goes out as its id only |
| a long session | nothing | the prompt hook says once per step that the context passed 100, 150, 200 thousand tokens |

Nothing else changes. No guard, no check of names or secrets and no test reads the switch. The cross check keeps
its model on purpose: it is the second reader of the anonymised copies, so lean mode spreads its reading over more
nights and never gives it a smaller model.

## The caps

A cap is per ISO week (UTC). The defaults are in `contextlean.CAPS`; a line of the host file changes one:

```
lean_cap_side = 10
lean_cap_lessons = 3
lean_cap_crosscheck = 600000
```

A job over its cap does not start and prints one line with the count, the cap and the name of this line. The
counts are in `<shared>/lean/<ISO week>.tsv` (the work user's jobs) and in `~/.local/state/awb/lean/` (everybody
else): a time, the job, a number and a model alias, nothing of a session. A count is a cost control, never a guard:
a session of the work user can write the file.

The build runner is not in the list: it has its own pot and cap (`build_model`, `key_week_cap_usd`).

## The client settings

`sudo awb context lean on` writes `/etc/claude-code/managed-settings.d/awb-lean.json` beside the hooks file of the
seal, which stays as it is:

```json
{
  "env": {
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "150k",
    "CLAUDE_CODE_DISABLE_1M_CONTEXT": "1",
    "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"
  },
  "model": "sonnet"
}
```

The file holds for every user of the host, the owner's sessions too. `awb context lean` says when the switch and
the file disagree (the line was typed by hand or the file was changed).

## Why these parts

Measured on the session records of 2026-12-01 to 2026-12-23 (owner and work user):

- 8.45 of 8.64 billion tokens were cache read: every call reads the whole context of its session again. At list
  prices that is 41 % of the cost, cache writes are 35 % and output 24 %. The median project session started at 33
  thousand tokens and peaked at 252 thousand.
- Of the 33 thousand tokens of a project session start the Workbench owns about 6 thousand (the work rules, the
  project `CLAUDE.md`, the start hook); the rest is the client (its system prompt and tools, the skill listing of
  the account plugins, the connector instructions).
- 38 of 64 side sessions of the projects ran on the largest model and 69 % of all calls on the second largest.
- 35 % of the fact lines the prompt hook showed were repeats of a line the same session had seen.
- The nightly cross check took up to 200000 tokens a night on the login.

So the mode acts on the model, on the length of a session and on the jobs that run by themselves. It leaves the
session start alone: its short form orders the session to read the three project files, which costs more than the
2 KB it leaves out.
