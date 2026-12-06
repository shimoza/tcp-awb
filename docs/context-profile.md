# The start context of a session

What a session of the Workbench loads before it does any work, measured by source, and what was cut. Measured on
2026-12-06 on the sealed host.

## Method

Run it again with:

```bash
awb context profile                       # all three kinds
awb context profile --kind project        # one kind
awb context profile --kind project --project tcp-q7m4   # a real project, as the work user
awb context profile --json
```

`awb/ctxprofile.py` measures each source in bytes and estimates tokens as bytes / 4. It reads file sizes and the
front matter of skills and agents, never prints content. A source that loads only under a condition is marked
`if` and stays out of the total. Sources the Workbench cannot change are left out: the client's own system prompt,
its tool definitions and the built-in skills of the app.

The three kinds and their sources:

| kind | sources |
|---|---|
| project (the work user in its project folder) | the work rules (the seal copies `seal/work-claude/CLAUDE.md` to the work user's `~/.claude/CLAUDE.md`), the project `CLAUDE.md` of the template (`projects._claude`), the skill listing of the work user (`skills/drafting`), the SessionStart answer and the first UserPromptSubmit answer of `awb hook` (each at most `hooks.INLINE_LIMIT` = 2000 bytes inline; a longer one goes to `.claude/hook-notes/`) |
| side (a side session of the steering session in the repository) | the owner's `~/.claude/CLAUDE.md`, the repository `CLAUDE.md` and `CLAUDE.local.md`, the first 200 lines of the auto memory index `MEMORY.md`, the listing of his skills, his enabled plugins (skills and agents) and the plugins of his claude.ai account, the hook answers |
| runner (a task of the build runner) | the home `CLAUDE.md` (the seal copies the repository's into the home template; the client runs with `--setting-sources user`, so the clone's own `CLAUDE.md` does not load again) and the fixed header `build.HEADER` of its first prompt |

The repository files are measured in the checkout the command runs from, so a cut on a branch shows before a
deploy.

## Before and after

| kind | before | after | saved |
|---|---:|---:|---:|
| project | 21706 bytes, about 5428 tokens | 21706 bytes, about 5428 tokens | 0 |
| side | 47651 bytes, about 11914 tokens | 46392 bytes, about 11600 tokens | 1259 bytes |
| runner | 2969 bytes, about 743 tokens | 2969 bytes, about 743 tokens | 0 |

The project session (after):

| source | bytes | share |
|---|---:|---:|
| work rules (the work user's `~/.claude/CLAUDE.md`) | 11607 | 53.5 % |
| project `CLAUDE.md` (the template, kind project) | 5786 | 26.7 % |
| hook SessionStart (receipt, SCOPE, STATE, OPEN, checks) | 2000 | 9.2 % |
| hook UserPromptSubmit (knowledge base block, notices) | 2000 | 9.2 % |
| skill listing (drafting) | 313 | 1.4 % |
| if: the work rules again, through the `@` import of the project `CLAUDE.md` | 11607 | if |

The side session (after):

| source | bytes | share |
|---|---:|---:|
| auto memory `MEMORY.md` | 21686 | 46.7 % |
| the owner's global `~/.claude/CLAUDE.md` | 7502 | 16.2 % |
| account plugins of the app (23 skills: cowork-plugin-management, design, legal, pdf-viewer, productivity) | 7348 | 15.8 % |
| `CLAUDE.local.md` | 5065 | 10.9 % |
| plugin awb (7 skills, 2 agents) | 1876 | 4.0 % |
| repository `CLAUDE.md` | 1851 | 4.0 % |
| own skills (command-center-ui) | 1000 | 2.2 % |
| hook SessionStart, twice (see finding 3) | 64 | 0.1 % |
| if: hook UserPromptSubmit (dev, desk and hand-over notes) | 2000 | if |
| if: hook UserPromptSubmit (dictation gate, a long dictated message) | 1547 | if |

The runner task: the repository `CLAUDE.md` 1851 bytes (62.3 %) and the header 1118 bytes (37.7 %).

## Findings

1. The `@` import in every project `CLAUDE.md` is dead or double. The template writes the path of the release the
   project was spawned from (`projects.RULES_FILE` resolves the `src` link). 25 of 29 projects on this host name a
   release folder that the deploy has pruned (3 releases are kept), so the import loads nothing. 4 name
   `/opt/tcp-awb/src/...`; of those, tcp-c22m and tcp-nhgw approved the external import, so they load the 11607
   bytes of the work rules twice. Every work session already gets the rules as the work user's
   `~/.claude/CLAUDE.md`.
2. The side session runs the awb plugin from the client's cache, version 0.2.0 of 2026-10-19: 6 of its 7 skills
   differ from `plugin/skills/` in the repository.
3. For the owner the client runs every `awb hook` twice: once from the managed settings (`/usr/local/bin/awb hook`)
   and once from the awb plugin (`awb hook`). The client drops only identical commands. The cost in context is
   one 32-byte line; the cost in time is a second pre-tool hook on every tool call.
4. The memory index is the largest single source of a side session (47 %): 130 lines at about 170 bytes each.
5. The project `CLAUDE.md` repeats five rules of the work rules: the start rule (167 bytes), knowledge base first
   (292), the lab run rule (290), German time (215) and review on his word (178). The work rules cannot drop
   them: an ask project's `CLAUDE.md` carries none of them. The project template cannot drop them either without
   changing pinned tests (`test_kf_kb_first.py`, `test_lr_lab_runs.py`, `test_berlin_time.py`).

## Cuts applied

| where | cut | bytes |
|---|---|---:|
| `CLAUDE.local.md` (this host, not in git) | five rules that the repository `CLAUDE.md` states word for word (no real names in the repository, material only through `awb intake`, standard library runtime, English and no em-dash, run the tests and never edit one to pass) and the migration note "They were in `CLAUDE.md` until the public edition of 2026-09-28" | 706 |
| `MEMORY.md` (the auto memory index) | five index lines of the dormant Codex work (UI queue, report Codex runs, Codex budget, use Codex tokens, Codex ends) merged into one line that keeps every file reachable | 553 |

No rule was dropped: each cut line still stands in the repository `CLAUDE.md` or in the merged memory line. The
work rules, the project template and the hooks are unchanged.

## Proposals left open

Each is a judgment call or needs a step only the owner takes.

| # | proposal | saves | whose step |
|---|---|---:|---|
| P1 | Drop the `@` import line from the project template and from existing projects (`rulesync` drop): the rules arrive as the work user's `~/.claude/CLAUDE.md` (finding 1). Changes `test_projects.py`, which pins the line | 11607 bytes in tcp-c22m and tcp-nhgw, 1 line elsewhere | his yes on the test change |
| P2 | Shorten every memory index line to 120 bytes at most (the hook after the link) | about 6000 bytes | steering session |
| P3 | Retire the older "READ FIRST" state lines of the memory index (State 2026-10-03, 2026-10-12, 2026-10-14, 2026-11-07, Session handover, Open items 2026-10-08) into the latest state file | about 1200 bytes | steering session |
| P4 | Switch off the account plugins of the app that the Workbench never uses (legal, design, productivity, cowork-plugin-management) | about 7000 bytes per side session | his step in the app |
| P5 | Global `~/.claude/CLAUDE.md`: the section "Dictated prompts" (1453 bytes) repeats what the dictation gate hook injects when it fires; keep its first two sentences. The section "Drafting style" (2066 bytes) repeats the drafting skill in the Workbench | up to about 3000 bytes | his file |
| P6 | Drop the five repeated rules from the project template (finding 5), once the pinned tests are changed with his yes | about 1140 bytes per project session | his yes on the test change |
| P7 | Let the awb plugin's hooks skip on a sealed host where the managed settings run them, or name `/usr/local/bin/awb` there (finding 3) | 32 bytes, one hook run per tool call | development |
| P8 | Update the awb plugin in the owner's client (finding 2) | none, current skills | his step |
| P9 | Runner header: "Read CLAUDE.md first" and the test and CHANGELOG lines repeat the home `CLAUDE.md` the client already loaded | about 200 bytes per task | development, `build.HEADER` is pinned |
