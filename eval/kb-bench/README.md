# The model bench of the knowledge base

Thirty typical questions about T Cloud Public (TCP), asked of a model before a task class moves to it. A prompt
does not survive a model change by itself: run the set on the new model first, then switch.

The set holds platform facts only, no customer, project or tenant. Each question names the fact of the knowledge
base that proves its answer (grade live, class stable or api) and carries a mark of that fact's statement.

| category | count | about |
|---|---|---|
| limits | 12 | default quotas and limits |
| flavors | 3 | what a flavor allows and how it fails |
| api | 10 | error codes, paths, field names, two answers in a sentence |
| negative | 5 | what TCP does not offer or does not do |

## How to run it

```bash
awb kb bench run --model fable --class judgment
```

```bash
awb kb bench compare opus fable
```

`run` asks each question with its proving fact and the nearest other facts of `awb kb find`, scores the answer and
writes one file under `<shared>/kb-bench/`. `compare` shows the questions on which two runs differ.

## Grading

| type | right when |
|---|---|
| `number` | the first number of the ANSWER line is the expected one (`tolerance` allowed) |
| `name` | an accepted name stands in the ANSWER line as a whole word and no `forbidden` one does |
| `yesno` | the ANSWER line says the expected yes or no |
| `text` | a judge model, never the one tested, says the answer matches the expected one |

A right value without the `ANSWER:` line or without the proving fact in the `FACT:` line is `partial`. "unknown" is
wrong. A question whose fact is retired or changed since the review is `stale` and is not asked.

## Keeping it current

`awb kb bench check` names the questions that no longer fit their fact. Read each one against the fact, fix the
question or its expected answer, then `awb kb bench check --stamp` marks the statements as read.
`awb kb bench candidates` proposes live facts for new questions; a question goes into the file by hand.

Tests: `.venv/bin/pytest tests/test_kb_bench.py`. They use a stand-in model and call no model.
