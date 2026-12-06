# The cross-check of the anonymisation

Design of `awb anon crosscheck` (`awb/crosscheck.py`), 2026-12-06.

## Why

The name finder of the intake (wipe mode, `awb/intake/wipe/`) is measured against its own calibration pack
(`awb board show`: "wipe: L leaks, M losses of N"). The pack holds the shapes we thought of. Every filter has blind
spots it repeats, so a reader that was built another way has to look at the real output. A second model reads the
anonymised copies each night, its findings are logged, the owner decides each one and a real miss becomes a rule.
We promise a process and a stated residual risk (`docs/residual-risk.md`), never 100 percent.

## What it reads

Only the copies of the outbox: `<shared>/outbox/<CUST-XXXX or tcp-xxxx>/` with files named by a file id
(`F-AB2C.md`) or a paste name (`mail-2026-12-01-1.md`). Never an original, the vault, a report or the intake log.
A folder or file that is a link is not followed. The copy is opened below the outbox step by step with
`O_NOFOLLOW`. A copy is read again only when its content changed (`checked.tsv` holds its sha256), so a night with
no import costs nothing. `--since DATE` limits the run by the change time (the last 7 days without it), `--all`
lifts the limit.

## What the model gets and gives

The copy in numbered lines, in parts of at most 24,000 characters, with one fixed system prompt: the codes and
tokens of the filter are correct and never a finding, a finding is a person, company, place, mail, phone, address,
id or other identifying data still written out. The answer is one JSON object per finding with line, kind and the
words. The words are used once in memory to find the columns on the line and are dropped. An answer line that
cannot be laid to the text (no such line, words that are not there, a replacement of the filter) is counted and
not logged.

## The log

`<shared>/crosscheck/` (mode 640, the owner and the work user read it):

- `findings.tsv`: id (`XC-0001`), day, code, file, line, columns, kind, model, state, sha256 of the copy, day of
  the decision. No value. A state is candidate, confirmed, pattern or refused.
- `checked.tsv`: code, file, sha256, day, model.
- `runs.tsv`: time, model, pot, copies, calls, findings, tokens, USD and how the run ended.

`awb anon crosscheck log` prints the candidates as `XC-0001 candidate person CUST-Q7M4/F-AB2C.md:14 columns 16-28`.
`awb anon crosscheck status` prints the counts and the last run.

## The model and the pot

The task class is mechanical, the cheapest class of the model budget (`awb budget model mechanical`). The command
takes the model and the pot of the decision of now and the table of normal mode when it cannot read one.

- pot login: the client of the user who runs the command, one answer per call, no tool, no session, as `awb write
  translate` starts it.
- pot key: the Ask path with its key and its daily token budget. Half of the day's tokens stay for the Ask page and
  a call counts no question of the page.

The command never takes the other pot when the path of its pot is missing. It stops with one line. `--model` names
another model of the same pot. The key and pot rules of the budget are unchanged.

## The cost cap

Two caps per run, both in the unit file:

- `--max-tokens` (200,000): checked before every call with the size of that call (characters / 3 plus the answer
  limit of 2,000 tokens). A call that would pass the cap is never made. A path that reports no usage counts with
  this estimate.
- `--max-usd` (1.00): the cost the client reports is summed and the run stops once the sum reaches the cap. The Ask
  path reports no cost, there the token cap and the daily budget of the Ask path are the limit.

A run that stops ends with exit 3. Every copy it finished is saved, the rest waits for the next night.

## From a miss to a rule

The owner looks at the line of the copy (`code/file:line`) and decides:

- `awb anon crosscheck refuse XC-0001`: a false alarm. Nothing changes.
- `awb anon crosscheck confirm XC-0001 [--as person|company|place]`: a real miss. The command reads the words at the
  logged columns from the copy (it must be unchanged since the finding) and registers them as a form through
  the review path of the intake (`candidates.apply`, the write behind a marked line of `awb register review`): a
  person or place under the customer, a company under a code of its own. The matcher finds a registered form
  before every guessing rule, so the next import wipes it and `awb import CODE --redo` writes the old copies again.
  No second rule store exists.
- A confirmed finding of another kind (mail, phone, address, id, other) has no register form. It gets the state
  pattern. Development adds a case of that shape with invented values to the calibration pack
  (`calibration/redteam/wipe/`) and fixes the rule, as for every other leak of the pack.

`confirm` writes the register, so it is the owner's: refused for the work user and inside an assistant session.
`refuse`, `log` and `status` carry no value and run anywhere.

## The nightly run

`seal/awb-anon-crosscheck.service` and `.timer`: once a night at 02:40 German time as the work user, which reads the
outbox and can read neither the vault nor an original. The files are in the repository and `seal/setup.sh` does
not install them yet. The steering session installs and enables them with the deploy.

## What it does not do

- It does not change a copy. A found value stays in the copy until the owner confirms and runs the redo.
- It does not prove a copy clean. The second model has blind spots too. An empty log is no proof.
- It sends anonymised text to the model the sessions use anyway. A missed name in that text reaches the model, as
  it does when a session reads the copy.
