# Service demand

How often we actually need each T Cloud Public (TCP) service, so that the facts of a service we use often stay in
very good shape and a service we practically never need is not refreshed ahead of demand (the owner's word of
2026-12-06; example: MRS and DLI, hardly used since July, run live only when a partner asks a concrete question).
For now this is an observation and a hint to the recheck queue. Nothing is deleted.

```bash
awb kb demand [--weeks N] [--json] [--write]
```

Code: `awb/demand.py`. Tests: `tests/test_service_demand.py`.

## The signals

Each signal is dated, carries a service and is already written by the Workbench. A service is a tag of
`rules/tags.txt`; tags that name a topic, a tool or a contract (security, migration, pricing, terraform...) are left
out (`NOT_SERVICE`). A lab service name that differs from its tag is mapped (`premium-waf` to `waf`, `rms` to
`config`, `gaussdb-nosql` to `geminidb`, `gaussdb-mysql` to `taurusdb`, `swr-api` to `swr`, `antiddos` to `anti-ddos`).

| Signal | Source | Counts | Why |
|---|---|---|---|
| ledger | `<shared>/ledger/YYYY-Www.jsonl` | one per service tag of an entry, in the week of its date | every piece of work is logged with its tags; dated and codes only |
| lab | `notes/lab-runs/<run>.log` and `full/` of every project | one per log, service and week (the `## TIME METHOD SERVICE PATH` line) | a live run is the most expensive use of a service; one count per run, so a run of 7000 calls does not drown the rest |
| kb | `<shared>/recheck/history.tsv` | a dispute once; the facts added to a service once per day | a dispute is a project that needed the fact; a harvest of thirty facts is one day of demand |

The rechecks of our own runs (confirmed, amended, refuted, not run) are not demand and are not counted.

Looked at and not used:

- `awb kb find` queries and hits: nothing logs them today. Logging every find would add a write to a read path of
  every session and of the Ask page. A follow-up if the three signals above prove too coarse.
- `awb cloud call` outside a lab run: the key service logs no per-call service on the shared side; the calls of a
  run are in its log (signal lab).
- The lab run records of the key service (`<vault>/lab-runs/`): owner side, inside the vault. A working session
  never reads there.
- SCOPE.md and STATE.md mentions: not dated (a mention lingers long after the work), free text.
- `awb dev ask` and desk notes: free text with no service field; the work they lead to shows up in the ledger.

On the live host on 2026-12-06: 551 ledger entries and 134 lab run logs (304 MB, 2.2 s for the full scan) in the
last 12 weeks; the check history did not exist yet, so the kb signal starts with the first run that writes it.

## The classes

Over the last 8 ISO weeks, the current week included:

| Class | Rule |
|---|---|
| hot | a signal in at least 3 of the last 4 weeks |
| warm | a signal in the last 8 weeks, not hot |
| cold | no signal in the last 8 weeks (a service known only from the facts of the knowledge base) |
| on-request | a costly service (`COSTLY`: MRS, DLI) that is not hot, whatever its weeks |

A costly service asked once stays on request: one question is answered by a run for that question, not by keeping the
facts fresh. It becomes hot when it is asked in 3 of 4 weeks.

## The recheck queue

`awb kb recheck-run` (`awb/tcp/recheck.py` `pick`) and the queue counts of the owner status (`awb/factqueue.py`
`counts`) read the classes from the demand file:

- The run takes the facts of hot services first, then warm (and services the file does not name), then cold; inside
  a class the order is as before (error rate, then expiry).
- A fact of a service on request goes to the list "service on request" instead of the run, unless a project disputed
  it (`awb kb dispute`) or the run names it with `--id` (a project's question). Such a fact ranks with the hot ones.
- The fact stays in the knowledge base and in the queue counts (`on request`). A negative and a short-lived fact
  (price, availability, stock, flavor list, quota) keep their rules: they never leave the queue, so they show as on
  request and return the moment a question comes.
- Without the demand file, or with one older than 8 days, there is no hint and the queue works as before.

## The file

`<shared>/recheck/demand.json`, group readable (664), codes and counts only: no project code, no text, no path. The
hourly work-side job `awb report --codes --to-shared` (`awb-report-codes-work.timer`, as the work user, who can read
the project folders) writes it once a day, the first run after midnight; a failure is one note line and never fails
the report job. `awb kb demand --write` writes it by hand. No new timer. Its shape, shortened:

```json
{"today": "2026-12-06", "weeks": ["2026-W38", "...", "2026-W49"], "signals": ["ledger", "lab", "kb"],
 "rule": {"hot": "...", "warm": "...", "cold": "...", "on-request": "..."},
 "read": {"ledger": 551, "lab": 134, "kb": 0}, "unreadable": {"ledger": 0, "lab": 0, "kb": 0},
 "classes": {"hot": 13, "warm": 37, "cold": 20, "on-request": 2},
 "services": [{"service": "vpc", "class": "hot", "total": 89, "last": "2026-W49",
               "weeks": {"2026-W49": {"lab": 29, "ledger": 1, "total": 30}}}],
 "generated": "2026-12-06T15:40:00Z"}
```

The owner console reads this file: the owner's status timer (`awb/tcp/owner.py` demand) takes the weeks, the class
counts and one total per service and week into the status field `demand`, and the System view shows the panel
Service demand: four tiles (hot, warm, cold, on request) and the heatmap, one row per service, one cell per week,
shaded by its count. A missing file or one older than 8 days shows "not written yet".
