# Inquiry capture

What customers and partners ask in the projects and where the facts fall short, so that we can decide which features
the public TCP Facts MCP server needs (the owner's wish of 2026-12-08: one project gets about one question a day on
a database service and nothing recorded what was asked or whether a fact answered it). The capture is permanent and
cheap; the report is read-only.

```bash
awb ledger add --kind inquiry --qtype TYPE --services rds,obs --facts KB-XXXX --gap none --done "what was asked"
awb kb questions [--weeks N] [--json]
```

Code: `awb/inquiries.py`, `awb/ledger.py` (the fields), `awb/kbfirst.py` (the misses). Tests:
`tests/test_inquiry_capture.py`.

## The two signals

| Signal | Source | What a line carries | Who writes it |
|---|---|---|---|
| inquiry | `<shared>/ledger/YYYY-Www.jsonl`, an entry of kind inquiry with a `qtype` | the question type, the services, the ids of the facts that answered it, the gap | the project session, one entry per question it answers (the project rules ask for it) |
| miss | `<shared>/kb-misses/YYYY-Www.jsonl` | the date, the project code, service keys, the count of facts found | the prompt hook, when a new task finds fewer than 2 facts |

### The inquiry fields

- `--qtype`: one of offered, limit, flavor-sizing, price, migration-path, mapping, api-behaviour, how-to, compliance,
  other. Only with `--kind inquiry`.
- `--services`: the service keys the question was about, with commas or repeated. A key is a tag of `rules/tags.txt`
  that names a service, the same keys `awb kb demand` counts; a topic tag (migration, security) is refused.
- `--facts`: the ids of the facts that answered it (`KB-XXXX`), repeated or with commas.
- `--gap`: `none`, or one short line (500 characters at most) what no fact covered. It is a ledger text like `--done`:
  one line, kept as written, with no name check inside the ledger (what leaves the host is checked at its exit). Write
  it as a plain description of the missing knowledge, never with a name.

An entry without the four fields stays valid, so every older week file reads as before. An inquiry is counted as
answered by the facts when it names at least one fact and no gap.

### The misses

The prompt hook already looks up the closest facts when a task starts (`awb/kbfirst.py`). When that lookup counts
fewer than 2 facts in a TCP project, it appends one line. The services are the tags of the project's SCOPE.md and the
words of the prompt that are service keys of `rules/tags.txt`: a closed list, so no other word of the prompt can
reach the file. The prompt text is never written, because a prompt can carry a name. The write is best effort: a week
file stops at 4 MB, a failure is silent and the prompt goes on.

## The report

`awb kb questions` reads the last 8 weeks (`--weeks N`, 1 to 104) and prints:

- the count of recorded questions and the share answered by facts;
- one row per question type and service: asked, answered, gaps;
- the gaps, newest first, with date, project code, type and services;
- the new tasks with fewer than 2 facts, per service;
- the candidates for the MCP server: a question type with 3 or more gaps, or a service with 3 or more gaps and
  misses together, the most first.

`--json` gives the same as data. The owner console shows the report in the System view under "Customer questions"
(the status field `questions` of `GET /api/owner/state`, schema `OwnerQuestions`).

## How to read a candidate

A candidate is a lead, not a decision. A service with many gaps says which facts to harvest first. A question type
with many gaps says which kind of tool is missing: many `flavor-sizing` gaps point to a flavor table for more services
than ECS, many `migration-path` or `mapping` gaps to a mapping tool, many `how-to` gaps to facts the tools cannot find
by their words. Misses without gaps mean the sessions started tasks the facts did not cover and nobody recorded the
question: look at the project's ledger first.

`awb report --by questions` is another count (the replies of a session that end with a question to the owner).
