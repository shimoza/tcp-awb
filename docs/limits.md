# Guard limits of the Workbench

Every time, size, count and rate limit in `awb/`, `seal/`, `recipes/` and `pyproject.toml` that can stop, refuse,
kill, hold, retry, throttle or expire real work, with why it exists, what happens when it fires and whether it is
still right. An old guard limit does real damage when nobody remembers it: the 30-minute cap of the recheck run
(L-LAB-3) blocked 34 facts until it was lifted. Read this file before a limit is added or raised, and add a row for a
new one.

The audit of 2026-12-06 (at 330393c61) found 150 guard limits and 192 display and read caps. The commit of a row is the
oldest commit that names the constant; c0b8a7b49 is the public edition of 2026-09-28, so an older limit shows that
hash. Verdicts: right, fixed (with the commit), or owner (a judgment call, with the default the Workbench takes unless
the owner says otherwise).

## Summary

Fixed on 2026-12-06 (8):

- L-LAB-3 `RECHECK_LIFETIME` 30 min: a write-tier recheck keeps each recipe's own guard (at most 120 min);
  `awb kb recheck-run --cap-minutes N` cuts a run on purpose (53c2e78ed).
- L-SES-1 `LIVE_MINUTES` 30 min: the claim heartbeat moves on every write and turn end, not only on a prompt (330393c61).
- L-KEYS-2 `LEAVE_WAIT` 70 s to 200 s: a deploy no longer clears the keys under a running lab run end (1ee8af691).
- L-LAB-7 migrate-veeam egress default 20 to 10 min: the defaults fit the run's own budget of 105 min (1ee8af691).
- L-HOST-1 and L-EVENTS-1 `TRANSFER_HOURS` 6 h to 24 h: a deploy no longer cuts off a live winlab transfer of
  more than 6 h; three transfer tests replaced.
- L-TEST-2 the 128 KiB argument of `node -e`: the six console page tests feed their program through standard input.
- L-IMPORT-4 console material processing 120 s to 900 s: the console import waits for the extraction it wraps.
- L-MISC-1 tenant alias window: `seal/work-claude/CLAUDE.md` names the test tenants tcp-NNNNN; the cut stays. The
  lab run rule of the project template, the `--tenant` help and the commands guide name tcp-NNNNN too (2026-12-06).

Left to the owner, with the default (24):

- L-LAB-5 `KEYED_RUN_SECONDS` 115 min: one recipe's budget as a bare number, 0 min of slack. Default: keep, tie it to
  the recipe by a test.
- L-LAB-9 sqlbackup inner timeouts longer than the outer wait. Default: cut them at the next live run of the recipe.
- L-WEB-2 gateway body deadline 20 s for a 25 MB upload. Default: measure one upload first.
- L-BUILD-1 `SUITE_SECONDS` 45 min, a stopgap of Q-0013 (187 suites took 451 to 1243 s). Default: keep, back to 30 min
  when Q-0013 closes.
- L-BUDGET-5 `key_expiry` 2027-01-31. Default: renew both keys before that day.
- Default keep: L-LAB-1 `MAX_LIFETIME` 120 min, L-LAB-10 sqlbackup `MAX_MB` 10 GB, L-LAB-19 sqlserverkey 14 days,
  L-LAB-26 recipes with zero slack, L-KEYS-1 lease 15 to 60 min, L-KEYS-7 answer caps 8 and 16 MB, L-KEYS-8 `max_mb`
  100, L-CHECK-3 check learn 30 min, L-HOOK-1 `HOOK_BUDGET` 50 s, L-BUILD-12 `MAX_COMMITS` 5, L-BUDGET-1 key week cap
  25 USD, L-BUDGET-3 Fable cap 150 USD, L-IMPORT-1 import --auto 50 min, L-IMPORT-2 `REDO_WAIT` 30 min, L-KB-3 read
  tier 1 h, L-DOC-1 doc fetch 60 a minute and 1000 a day, L-WEB-1 sign-in lockout, L-WEB-3 owner session 1 h.

## Alert channels

The channels that tell the owner something and how each is proven alive (`awb watch channels`, `awb/channels.py`,
the console tile Alert channels). Every owner mail takes one way: the key service's notify to the SMN topic
`notify_topic` of keys.conf.

| Channel | Who sends or writes | Proof | Silent or failing when |
|---|---|---|---|
| mail | the daily list (awb-owner-mail.timer 08:00), the pushes of the minute timer (awb/events.py), the build runner and its nudge, the recheck watch, awb ui watch | the key service records every notify | the last notify failed; no mail for 8 days (the weekly test sends one) |
| delivery | the SMN topic | the subscriptions of the topic counted by status, once a day | no confirmed subscription; no check for 2 days |
| cts-alert | the cloud, on a new access key of the bucket tenant (`awb tenant setup --alerts`) | the CTS notification `awb_new_access_key` read once a day | absent or disabled |
| host-watch | awb-host-watch.timer, every 15 min | its state file | stale (45 min) or never written |
| owner-status | awb-owner-status.timer, every minute | its status file | older than 5 min (the console marks it itself) |
| timer NAME | every awb timer job with a rhythm in `channels.RHYTHMS` | the start of its last run | no run for twice its rhythm plus 10 min; the last run failed |

The weekly test mail goes only to the owner's topic, only when no other mail went out for 7 days and at most once in 7
days; the key service refuses a second one. Not covered: the owner's own crontab (`nightly-cli-update` and the billed
pull) is not in this repository; its log ages are a row for the owner (default: leave them to the host watch of the
old setup and check them by hand once a week). The CTS alert is read on the bucket tenant only (default: keep; a tenant
set up with `--alerts` on another topic is read by `awb tenant` itself).

## Mirrors

| Pair | Values today | Agree |
|---|---|---|
| status_shape `REQUEST_MINUTES_MAX` vs ledger `MAX_MINUTES` | 6000 / 6000 min | yes |
| status_shape `REQUEST_TEXT_MAX` vs ledger `MAX_TEXT` | 2000 / 2000 | yes |
| migrateveeam `keyed_run_minutes` vs labadmin `keyed_run_seconds` | one table: migrateveeam reads labadmin's (2026-12-15) | yes |
| labadmin `KEYED_RUN_SECONDS` vs recipes/sql-backup-obs.json budget + teardown | 115 / 95 + 20 = 115 min | yes, as a literal: a recipe edit drifts silently |
| recheckwatch `MAIL_MAX`, ownerwait `MAIL_MAX` vs keys `NOTIFY_MAX` | 4000 / 4000 / 4000 | yes |
| nowhealth `LAB_SOON` vs winlab `WARN_MINUTES` | 60 / 60 min | yes |
| board `CHECKS_SHOWN` vs build `CHECKS_SHOWN` | 3 / 3 | yes |
| deploy `TRANSFER_HOURS` vs events `TRANSFER_HOURS` | 24 / 24 h | yes (see L-HOST-1) |
| fplearn `CHECKS_A_MINUTE` vs vault `RATE_LIMIT` | 500 / 600 a minute | by design: 100 a minute left to the owner's prompt hook |
| tcp_facts_mcp `STALE_DAYS` vs dataset `STALE_DAYS` | 21 / 21 days | yes |
| gateway `MAX_UPLOAD` vs bucket_layout `MAX_UPLOAD` | 25 / 25 MB | yes |
| status_shape `IMPORTS_MAX` vs ownerextra `IMPORTS_MAX` | 5 / 5 | yes |
| extract/pdf.py unit properties vs seal/setup.sh `extract_prefix` | RuntimeMaxSec=120 MemoryMax=512M / the same | yes (the sudoers line needs them equal) |
| winlab `MINUTES_MAX` vs winbroker `RUN_TIMEOUT_MAX` | 1440 min / 86400 s | yes |
| hooks `CAREER_DUE_DAYS` vs career `DUE_DAYS` | 90 / 90 | yes |
| throttle `MIN_INTERVAL` vs keys `RATE_LIMIT` | 0.25 s (240 a minute a host) / 240 a minute | yes |

## LAB

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-LAB-1 | `MAX_LIFETIME` | 120 min | awb/tcp/lab.py:127 | The ceiling of any recipe's guard, whatever it says (f92e0b52d 2026-10-11). | A recipe whose guard asks more is refused by the cost guard. sql-backup-obs asks exactly 120. | owner: there is no room for a slower SQL test. default: keep 120 min |
| L-LAB-2 | `MAX_RESOURCES` | 12 | awb/tcp/lab.py:125 | The most creates of a recipe (f92e0b52d). | A recipe with more creates is refused. The largest is elb-health with 9. | right |
| L-LAB-3 | `RECHECK_LIFETIME` | 30 min | awb/tcp/lab.py:129 | The recheck run cut every recipe to 30 min (355726469 2026-10-14). | It blocked 34 facts for weeks. | fixed 2026-12-06 (53c2e78ed): each recipe keeps its own guard (at most `MAX_LIFETIME`) unless `--cap-minutes N` is given |
| L-LAB-4 | `GONE_WITHIN` | 180 s | awb/tcp/lab.py:140, awb/tcp/recheckwatch.py:65 | A delete must be proven gone within this time (f92e0b52d, 40c6b92f2). | The resource counts as left: lab exit 4 and the recheck skips every later entry. | right |
| L-LAB-5 | `KEYED_RUN_SECONDS`, `KEYED_RUN_SECONDS_BY_TENANT` | (95+20)*60 = 115 min; bytg-key 720 min (owner's word 2026-12-15) | awb/tcp/labadmin.py | S5 of the review of the sql-backup F5: a run that holds a server with the tenant key ends by itself (9a8f71c42 2026-11-28). | The key service ends the run and deletes what it recorded at the budget of its tenant from the start, at the next lab call. | owner: one recipe's budget as a bare number with 0 min of slack, and it also ends every keyed migrate-veeam run. Default: keep 115 min, add a test that ties it to recipes/sql-backup-obs.json |
| L-LAB-6 | `keyed_run_minutes`, `BUDGET_SPARE` | the tenant's budget (115 min, bytg-key 720), 10 min | awb/tcp/migrateveeam.py | Reads L-LAB-5: the waits must fit into the budget less 10 min (52371033e 2026-11-30). | `budget_refusal` refuses before the start; every wait stops at the budget less 10 min. | right (mirror agrees) |
| L-LAB-7 | migrate-veeam default waits | boot 15 + phase 1 50 + phase 2 30 + egress 20 min | awb/tcp/migrateveeam.py:378-384, :403 | The defaults of the run options (52371033e). | With `--egress-owner-word` and a target image the waits add up to 115 > 105: refused before the start with the defaults. | fixed 2026-12-06 (1ee8af691): the egress window defaults to 10 min, so 15 + 50 + 30 + 10 fit 105; a longer window needs shorter phases |
| L-LAB-8 | `EGRESS_MAX_MINUTES`, `--egress-minutes` | 60 min | awb/tcp/labadmin.py:1695, awb/tcp/migrateveeam.py:1025 | The owner's decision D2 of 2026-11-30: the helper's internet window (52371033e). | A longer egress window is refused. | right |
| L-LAB-9 | sqlbackup inner timeouts | docker pull 1800 s, fill 3600 s, backup 5400 s | awb/tcp/sqlbackup.py:325, :375, :381 | The script on the keyed server (ae3fd0dc0 2026-11-28). | Never: the recipe waits at most 4200 s for the result (recipes/sql-backup-obs.json:213) and the key service ends the run at 115 min. | owner: the inner timeouts can never fire before the outer wait, so a slow step reads as no result. Default: cut them to fit the 70-minute wait (pull 10, fill 25, backup 30 min) at the next live run of the recipe |
| L-LAB-10 | sqlbackup `MAX_MB` | 10240 MB | awb/tcp/sqlbackup.py:43 | "10 GB keeps the run inside its time budget" (ae3fd0dc0); no measurement is cited. | A larger test database is refused. | owner: default: keep 10 GB |
| L-LAB-11 | sqlbackup `WAIT_MINUTES` | 15 min | awb/tcp/sqlbackup.py:59 | The wait for the SQL Server of the container to answer (ae3fd0dc0). | The script ends without a result. | right |
| L-LAB-12 | diskreader `WAIT_MINUTES`, `MAX_FILES` | 20 min, 20 files | awb/tcp/diskreader.py:42, :41 | The reader script (33cc8b5ca 2026-11-25). | It stops waiting; more than 20 files is refused. | right |
| L-LAB-13 | `CRED_SECONDS`, `RENEW_MARGIN` | 3600 s, 600 s | awb/tcp/labadmin.py:96, :94 | The temporary credential of a run, renewed 10 min before its end (3c75a7f60 2026-10-28). | It is renewed, so it never fires inside a run. | right |
| L-LAB-14 | `END_BUDGET`, `END_PASSES` | 150 s, 6 passes | awb/tcp/labadmin.py:100-101 | The end of a run (3c75a7f60). | Deletes left after it are reported as failed; a second `end` tries again. | right |
| L-LAB-15 | labclient `TIMEOUT` | 200 s | awb/labclient.py:86 | "The end of a run takes at most about 150 s" (3c75a7f60). | The client gives up on one request. | right |
| L-LAB-16 | `STALE_SECONDS`, `STALE_READS` | 24 h, 20 reads | awb/tcp/labadmin.py:1427, :1429 | `awb lab run status` reads old creates again (db4ebc877 2026-12-05). | Status only. | right |
| L-LAB-17 | labruns `OLD_AFTER` | 2 h | awb/labruns.py:22 | A run open longer is an owner item (3c75a7f60). | Report only, no kill. A run at `MAX_LIFETIME` 120 shows up as old right at the edge. | right |
| L-LAB-18 | `KEPT_DAYS`, `ANSWER_HOLD_DAYS` | 7 days, 15 days | awb/labruns.py:23, :26 | A kept create is shown for 7 days (591ee128a); a run that backs an answer holds for 15 days, the RDS stop limit (58371ab19 2026-12-02). | After 15 days the run is reported and ended as any other. | right |
| L-LAB-19 | sqlserverkey `EXPIRE_DAYS` | 14 days | awb/tcp/sqlserverkey.py:37 | The fill key of the SQL Server tests (9a8f71c42). | After 14 days sql-backup-obs is refused until the owner runs `awb tenant sqlserver` again. | owner: default: keep 14 days |
| L-LAB-20 | `lab_obs_max_gb` (`DEFAULT_MAX_GB`), `FETCH_MAX_GB` | 200 GB, 16 GB | awb/tcp/labobs.py:108, :134 | Large objects in a lab run (a245853f0 2026-11-03); vendor appliance fetch (412a3854c 2026-11-10). | A larger object or download is refused with the limit named. | right |
| L-LAB-21 | `PART_TIMEOUT`, `PAUSES`, `REPLACED_RETRIES` | 300 s, 5 tries, 3 | awb/tcp/labobs.py:118, :116, :279 | Multipart parts (a245853f0); record race C-424 (74de3dfb3). | The job fails and resumes with the same put or get. | right |
| L-LAB-22 | `MAX_LIVE` | 4 jobs | awb/tcp/labobs.py:122 | Concurrent OBS jobs (a245853f0). | A fifth job is refused until one ends. | right |
| L-LAB-23 | `LINK_DEFAULT`, `LINK_MAX`, `LINK_SLACK` | 60 min, 12 h, 300 s | awb/tcp/labobs.py:143, awb/tcp/labadmin.py:97 | The presigned link of tcp-bytg ask 16 (7f23ad6a7 2026-11-24). | The link expires. | right |
| L-LAB-24 | `EXIT_RATE_WAIT` | 75 s | awb/tcp/labobs.py:1635 | The exit check waits out the vault rate limit (a15d011ae 2026-12-02). | The link is refused after it. | right |
| L-LAB-25 | projecttags `NEUTRAL_DAYS` | 14 days | awb/tcp/projecttags.py:42 | The expiry tag of a create on a customer tenant (6b711ca5e 2026-11-30). | Label only. | right |
| L-LAB-26 | recipe guards | budget + teardown = lifetime: ecs-boot-ssh 45/45, ecs-flavor-boot 30/30, rds-create-refusal 30/30, smn-http-confirm 30/30, sql-backup-obs 115/120 (keyed 115) | recipes/*.json | `lab.validate` allows budget + teardown up to the lifetime. | A step that overruns its budget is cut by the guard with no spare. | owner: default: keep (the guard is the outer bound by design) |

## KEYS

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-KEYS-1 | `LEASE_MINUTES` | 15 to 60 min | awb/tcp/keys.py:136 | The temporary AK/SK of a project's Terraform set, IAM denied (de447981f 2026-10-08). | An apply that outlasts the lease fails halfway. leasecheck gives init, plan, apply and destroy 900 s each (awb/tcp/leasecheck.py:261). No clash with the lab lifetimes: lab runs and the recheck sign through the key service and take no lease. | owner: default: keep 60 min |
| L-KEYS-2 | `LEAVE_WAIT` | 70 s | awb/tcp/keys.py:250 | A handed-over service waits for its calls in flight; "a cloud call takes at most 60" (85aa0bdbc 2026-10-07). | At every deploy or `awb keys reload`, after 70 s the old process clears `tenants` and the lab keys. | fixed 2026-12-06 (1ee8af691): 200 s, longer than `CALL_TIMEOUT` and `END_BUDGET`; tests/test_limit_fixes_1206.py |
| L-KEYS-3 | `CALL_TIMEOUT`, `READ_TIMEOUT` | 180 s, 10 s | awb/tcp/keys.py:143, :142 | The socket of one call (9ce1827e9 2026-10-01). | The call fails. | right |
| L-KEYS-4 | `RATE_LIMIT` | 240 calls a minute a project | awb/tcp/keys.py:151 | F8 of the review of 2026-11-26: one looping session must not starve the others (9ce1827e9). | A refusal; a recipe signs more than 120 writes a minute and still fits. | right |
| L-KEYS-5 | `MAX_CONNECTIONS`, labclient `BUSY_WAITS` | 16 a socket, 0.2/0.5/1 s | awb/tcp/keys.py:144, awb/labclient.py:499 | The admin socket stays free (9ce1827e9); busy retries (1d6b0278e 2026-12-04). | `busy` after three tries. | right |
| L-KEYS-6 | `KEYED_UNKNOWN_SECONDS` | 300 s | awb/tcp/keys.py:218 | Ask 2026-11-30-tcp-xjg4-2: an unknown keyed server held every ECS write of a tenant (a15d011ae). | Writes to ECS, EVS and IMS are held for up to 5 min. | right |
| L-KEYS-7 | `MAX_BODY`, `MAX_ANSWER`, cloud `MAX_READ` | 256 KB, 8 MB, 16 MB | awb/tcp/keys.py:140-141, awb/tcp/cloud.py:60 | Bounds of a request and an answer (9ce1827e9, c0eef486c). | An API answer between 8 and 16 MB is read by the cloud client but is too big for the key-service socket. | owner: default: keep both |
| L-KEYS-8 | keys.conf `max_mb` (`bucket_layout.MAX_MB`) | 100 MB | awb/tcp/xchg.py:74, awb/bucket_layout.py:73 | The most the key service moves in one object (350f6ad8c 2026-10-02). | A customer file over 100 MB in `in/` stays there and is never imported. The 200 MB limits of the extractors never fire for bucket imports. | owner: default: keep 100 MB |
| L-KEYS-9 | throttle `MIN_INTERVAL`, `MAX_RETRY_AFTER` | 0.25 s, 30 s | awb/tcp/throttle.py:28, :30 | Calls spaced per host, the wait a 429 names (8000a2014 2026-09-29). | Slows calls; a longer Retry-After is capped. | right |
| L-KEYS-10 | `NOTIFY_MAX` | 4000 chars | awb/tcp/keys.py:260 | The longest owner mail through the admin socket (5932614f2 2026-11-08). | A longer mail is refused; both mirrors cut at 4000. | right |
| L-KEYS-11 | askkind `KIND_TIMEOUT`, receipt `RECEIPT_TIMEOUT` | 3 s, 5 s | awb/askkind.py:34, awb/receipt.py:45 | Hook waits on the key service (7e09ddcc3, 63319ee59). | The project counts as not ask; the receipt names the daemon missing. | right |
| L-KEYS-12 | bucket `TIMEOUT` | 190 s | awb/bucket.py:156 | The owner CLI over the admin socket (8f661e9fb 2026-10-16). | The call fails. | right |

## VAULT

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-VAULT-1 | `RATE_LIMIT`, `RATE_WINDOW` | 600 a minute per uid | awb/vault.py:84-85 | Check socket rate (c0b8a7b49). | "rate" answer, the connection is closed. | right |
| L-VAULT-2 | `RATE_BYTES` | 16 MB a minute per uid | awb/vault.py:86 | Review of 2026-09-27: a request is counted by its size (c0b8a7b49). | "rate". | right |
| L-VAULT-3 | `MAX_CONNECTION_SECONDS`, `READ_TIMEOUT` | 120 s, 10 s | awb/vault.py:82, :80 | One connection's life and one request (c0b8a7b49). | The connection is closed. | right |
| L-VAULT-4 | `GPG_TIMEOUT` | 300 s | awb/vault.py:78 | gpg calls (c0b8a7b49). | Encryption fails. | right |
| L-VAULT-5 | `MAX_CONCURRENT_SCANS`, `SCAN_WAIT` | 2, 5 s | awb/vault.py:91, :93 | The admin socket is never starved (c0b8a7b49). | A third scan waits. | right |
| L-VAULT-6 | `LOCK_WAIT`, `RELOAD_LOCK_WAIT` | 60 s, 20 s | awb/vault.py:102, :107 | The wait for an intake that holds the vault (c0b8a7b49, 85aa0bdbc). | Refused with "an intake holds the vault, reload later"; nothing breaks. | right |
| L-VAULT-7 | `MAX_CHECK_CHARS`, client `MAX_REQUEST` | 700 000 chars, 4 MB | awb/vault.py:89, awb/vault_client.py:19 | The client sends a long text in pieces (c0b8a7b49). | Never for a client that chunks. | right |
| L-VAULT-8 | vault_client `CLIENT_TIMEOUT`, `RECORD_TIMEOUT` | 60 s, 5 s | awb/vault_client.py:28, :250 | Client waits (8f80f9ffb, a0ab9cc5d). | The check fails closed; a block record is skipped. | right |
| L-VAULT-9 | `HANDOVER_DEADLINE`, `RELOAD_CLIENT_TIMEOUT` | 45 s, 75 s | awb/handover.py:36, :39 | D-T2j: the old daemon keeps serving when the new one is not ready (8f80f9ffb). | The reload fails, service goes on. | right |
| L-VAULT-10 | vaultd, keyd `TimeoutStartSec`, `RestartSec` | 120 s, 5 s | seal/awb-vaultd.service:17, seal/awb-keyd.service:18 | The daemons survive a code update (85aa0bdbc 2026-10-07). | Start failure, restart. | right |

## CHECK

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-CHECK-1 | check `RATE_WAIT` | 90 s | awb/check.py:97 | A command line run waits out the rate limit (c0b8a7b49). | The command fails after it. | right |
| L-CHECK-2 | fplearn `CHECKS_A_MINUTE` | 500 a minute | awb/fplearn.py:592 | It leaves 100 of the 600 to the owner's prompt hook; refused every night until 2026-11-08 (5932614f2). | Paces the night run. | right |
| L-CHECK-3 | check learn unit `TimeoutStartSec` | 1800 s | seal/setup.sh:1890 | The nightly learning at 03:17 (a0ab9cc5d 2026-10-22). | Paced at 500 a minute, a night run that needs more than about 15 000 checks is killed. | owner: default: keep 1800 s |
| L-CHECK-4 | fplearn `LOOKBACK_DAYS`, `KEEP_DAYS` | 35, 120 days | awb/fplearn.py:69-70 | Learning window and cleanup (a0ab9cc5d). | Older blocks are not learned, then removed. | right |
| L-CHECK-5 | gate `TEXT_LIMIT` | 8 MB | awb/gate.py:1180 | Q-0021: a 105 MB lab log held a commit 8 to 25 min (966f1e374 2026-11-20). | The commit is refused as too-large. Lab logs leave git at 2 MB first (lablog `LIMIT`). | right |
| L-CHECK-6 | gate `GIT_TIMEOUT` | 60 s | awb/gate.py:1466 | A hung hook refuses the commit (c0b8a7b49). | The commit is refused. | right |
| L-CHECK-7 | paste `MAX_BYTES`, `OWN_MAX_BYTES`, pastein `MAX_BYTES` | 1 MB, 8 MB, 1 MB | awb/paste.py:37, :39, awb/pastein.py:50 | The name check reads about 1 MB a second (6c73bf5fb, 4f41ab8dd). | A larger paste is refused. | right |
| L-CHECK-8 | hooks `MAX_WRITE_BYTES`, `MAX_DELIVERABLE_BYTES` | 4 MB, 1 MB | awb/hooks.py:230-231 | A check the client cancels is no check (c0b8a7b49). | The file is written but the session hears it is unchecked (exit 2). | right |

## HOOK

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-HOOK-1 | `HOOK_BUDGET` | 50 s | awb/hooks.py:228 | "Under the client's default limit of 60" (c0b8a7b49). plugin/hooks/hooks.json sets no `timeout`, so the client default applies; this repository cannot show what that default is today. | The hook stops itself and fails closed: the prompt, write or tool call is blocked. | owner: confirm the client's current hook default once. default: keep 50 s |
| L-HOOK-2 | `HOOK_RATE_WAIT` | 20 s | awb/hooks.py:227 | A hook waits out the vault rate limit (c0b8a7b49). | The hook fails closed. | right |
| L-HOOK-3 | `DRAFT_HOURS`, `DRAFT_SCAN_LIMIT` | 2 h, 2000 | awb/hooks.py:225, :1475 | The stop hook holds a reply that shows an unchecked draft (ede7a46f5). | The reply is held. | right |
| L-HOOK-4 | jobs `DEFAULT_BUDGET` | 100 s | awb/jobs.py:36 | A session command is killed after 120 s; a job stops cleanly before and resumes (c0b8a7b49). | Exit 3, run again to resume. | right |
| L-HOOK-5 | toolguard `_SHELL_LIMIT`, `_LOG_LIMIT` | 128 KB, 32 MB | awb/toolguard.py:39, :38 | Malformed calls are refused (6311c3e96 2026-11-17). | The tool call is refused. | right |
| L-HOOK-6 | kbfirst `SILENCE` | 2 h | awb/kbfirst.py:38 | A new task after 2 h without a prompt (a2f9384db). | Facts shown again. | right |

## SES

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-SES-1 | `LIVE_MINUTES` | 30 min | awb/sessions.py:19 | The claim heartbeat of a project session (c0b8a7b49). It moved only on a prompt. | A long turn lost its claim and a second session took the project. | fixed 2026-12-06 (330393c61): the heartbeat also moves on every write and at every turn end |

## BUILD

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-BUILD-1 | `SUITE_SECONDS` | 2700 s | awb/build_units.py:70 | D-S6; 45 min since 2026-11-19 as the stopgap of Q-0013, when the suite took 26 to 29 of 30 min (63319ee59). | The suite unit is killed: red. Measured in /srv/awb-build/runs: 187 suites, 451 to 1243 s, median 523 s. | owner: still a stopgap. default: keep 45 min, lower to 30 min once Q-0013 is closed |
| L-BUILD-2 | `FILE_SECONDS` | 1200 s | awb/build_unit_side.py:78 | One hanging test file is an error case and the others still report (04b05dce1 2026-11-19). | The file is red. | right |
| L-BUILD-3 | `PYTEST_LOCK_WAIT` | 1200 s | awb/build_units.py:66 | The suite waits for a session's pytest (9a8f71c42). | It runs without the lock; this wait comes before the suite clock. | right |
| L-BUILD-4 | `FAULT_SECONDS`, `RERUN_MAX` | 600 s, 20 nodes | awb/build_unit_side.py:54-55 | Stacks of a slow test; a broad failure is no flake (63319ee59). | Diagnostic dump; no rerun. | right |
| L-BUILD-5 | `CLOCK_RANGE`, default clock | 10 to 480 min, 90 min | awb/build.py:81, :75 | D-S6, the clock of one session (e76bac347). | Over the clock the unit is killed: `hung`. No task of the 103 in /srv/awb-build/runs ended hung. | right |
| L-BUILD-6 | `BUDGET_RANGE`, default budget | 1 to 100 USD, 10 USD | awb/build.py:79, :75 | D-S5, `--max-budget-usd` (e76bac347). | The client stops the session. | right |
| L-BUILD-7 | `PREP_SECONDS`, `HAND_SECONDS` | 600 s, 600 s | awb/buildrun.py:89, awb/build_checks.py:29 | Prepare and hand-in units (786d7446e, 63319ee59). | Held or red. | right |
| L-BUILD-8 | `RETRY_WAIT`, `PUSH_RETRY`, `MAX_ROUNDS` | 600 s, 600 s, 3 | awb/build_units.py:71, awb/buildrun.py:91, :94 | D-S4 one retry; a held push; rebase rounds (63319ee59, 786d7446e). | The task is held or red after them. | right |
| L-BUILD-9 | `FLOOR_BYTES` | 5 GB free | awb/buildrun.py:90 | Disk before a session is spent (786d7446e). | Held. | right |
| L-BUILD-10 | `BUNDLE_MAX`, `BLOB_MAX`, buildd `MemoryMax` | 512 MB, 16 MB, 2G | awb/build_checks.py:37-38, seal/awb-buildd.service:33 | B3: size every blob before a read (63319ee59, 2a202f6ff). | Red. | right |
| L-BUILD-11 | `CHECK_MAX_COMMITS`, `CHECK_FETCH_MAX` | 200, 900 s | awb/build_checks.py:948, awb/build.py:433 | `awb build check` of a branch (63319ee59); C-492, C-502 (3b08ee5c8 2026-12-05). | Refused; a dead fetch is taken and ended. | right |
| L-BUILD-12 | `MAX_COMMITS` | 5 | awb/build_checks.py:30 | One task, few commits (63319ee59). | `red: too many commits`. | owner: default: keep 5 |
| L-BUILD-13 | buildquick `STAGE_LIMIT` | 900 s | awb/buildquick.py:52 | UX15 quick check (839f4ef17). | A stage fails. | right |
| L-BUILD-14 | `PROBE_SECONDS` | 60 s | awb/build_probe.py:26 | Network probe (63319ee59). | Probe red. | right |
| L-BUILD-15 | `LOGIN_EXPIRY_STEP_MS` | 48 h | awb/build_unit_side.py:47 | K8: a login goes back only as a refresh (f6785b347). | The task's login is not copied back. | right |
| L-BUILD-16 | `NUDGE_MINUTES`, nudge unit | 15 min, 300 s | awb/buildrun.py:97, seal/setup.sh:1716 | A6: one mail when a task waits on him (22ea0547c). | A mail. | right |
| L-BUILD-17 | `WARM_SECONDS` | 300 s | awb/build_unit_side.py:74 | The bytecode warm pass (9a8f71c42). | The suite compiles from source; only slower. | right |
| L-BUILD-18 | risk `SIZE_CODE`, `SIZE_ALL` | 300, 2000 lines | awb/build_risk.py | The risk class of a diff, tuned on 40 commits of `main` (2026-12-14). | The diff is called HIGH; nothing is blocked. | owner: default: keep, look again after a month |

## TEST

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-TEST-1 | pytest `timeout` | 120 s a test | pyproject.toml:28 | A hang fails after two minutes instead of hours (55b800cc2 2026-10-10). | The test fails; a longer limit sits on the test with its reason. | right |
| L-TEST-2 | one argument of `node -e` | 128 KiB (Linux `MAX_ARG_STRLEN`) | tests/test_console_now_health.py:475, tests/test_owner_page_running_ended.py:68 and four more (before 2026-12-06) | The console tests hand the owner page and its script to node as one JSON argument. | The test fails with "Argument list too long". At 2026-12-06 the page left about 1.6 KiB: the tile Alert channels had to be cut to fit. | fixed 2026-12-06: the six tests run `node -` with the program on standard input, as tests/test_channels.py does; no argument carries the page |

## BUDGET

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-BUDGET-1 | `key_week_cap_usd` (`CAP_DEFAULT`) | 25 USD a week | awb/buildbudget.py:58, :323 | The cap of the key runs on the auto fallback (6646ae9e8 2026-11-22). | `held: key cap` for the rest of the ISO week; about 2.5 tasks at the default 10 USD budget. | owner: default: keep 25 USD |
| L-BUDGET-2 | `DEFAULT_WAIT` | 3600 s | awb/buildbudget.py:59 | A limit hit whose text names no reset (6646ae9e8). | The login is tried again after it. | right |
| L-BUDGET-3 | `fable_credit_cap_usd` | 150 USD | awb/budget_core.py:66 | D1-D5 of 2026-12-05 (32ea29888). | No more Fable from the credit; a warning. | owner: default: keep 150 USD |
| L-BUDGET-4 | `CLOSED_AT` | 95 % | awb/budget_core.py:49 | A weekly window per model closes (32ea29888). | That model is not chosen. | right |
| L-BUDGET-5 | `key_expiry` | awb-ask and awb-build 2027-01-31, warning 30 days before | awb/budget_core.py:76, :69 | The recorded end of the two API keys (32ea29888). | Warnings from 2027-01-01; the keys stop on 2027-01-31 (Ask page, translate, key runs). | owner: default: renew both keys before 2027-01-31 |
| L-BUDGET-6 | `auto_key_cap_max_usd`, `key_min_usd` | 100 USD, 20 USD | awb/budget_core.py:59, :67 | The rules of 2026-12-05 (32ea29888). | The cap of a decision; a balance warning. | right |
| L-BUDGET-7 | `SUB_STALE`, `BILLING_STALE_DAYS`, `SIDE_STALE_DAYS`, `FUTURE_SKEW` | 12 h, 8 days, 3 days, 600 s | awb/budget_core.py:41-45, :114 | Stale readings; P1-1 of the attacker review (32ea29888, af0c35d62). | A reading counts as unknown or stale. | right |
| L-BUDGET-8 | refresh `WEEKLY_BUDGET`, unit | 6000 s, 6900 s | awb/tcp/refresh.py:1363, seal/setup.sh:1996 | It ends before the read tier at 19:00 (a38c0289a 2026-11-09). | The run stops at 18:40 UTC; the unit kills at 18:55. | right |
| L-BUDGET-9 | ask `MAX_TOKENS`, `MAX_ROUNDS`; translate `MAX_TOKENS`, `MAX_SOURCE_CHARS`, `CLIENT_TIMEOUT` | 16 000, 4; 16 000, 60 000 chars, 900 s | awb/tcp/ask.py:63-64, awb/translate.py:64-74 | Model calls (403b8fbd0, 3891a20fc, 8a7d1953b). | The answer is cut or refused. | right |

## HOST

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-HOST-1 | deploy `TRANSFER_HOURS` | 24 h (6 h before 2026-12-06) | awb/deploy.py:130, :2965 | B-105: a deploy killed a 7.86 GB get on 2026-11-25 (b99e3f5e7 2026-11-26). | A transfer older than 6 h is left out of `open_transfers` even when its pid lives, so the deploy goes on and cuts it off with no line. | fixed 2026-12-06: 24 h, the longest winlab window (`MINUTES_MAX`); tests/test_deploy_winlab_transfer.py and tests/test_console_transfer_budget.py pin 24 h |
| L-HOST-2 | `WAIT_BUILD_TOTAL` | 3600 s | awb/deploy.py:128 | `--wait-build` (65e53a210 2026-10-14). | A default task (90 min clock) can outlast it; the deploy then leaves the build side out and exits 1, it kills nothing. | right |
| L-HOST-3 | `WAIT_TOTAL`, `UNLOCK_TRIES`, `RUNNER_GRACE` | 20 s, 3, 120 s | awb/deploy.py:139, :142, :126 | T1 one deploy command (444db8c13, 2a4452032). | The deploy reports failed. | right |
| L-HOST-4 | hostwatch `STALE_MINUTES`, `PLAN_TIMEOUT`, unit, timer | 45 min, 120 s, 300 s, every 15 min | awb/hostwatch.py:58, :62, seal/awb-host-watch.service:30, seal/awb-host-watch.timer:6 | The drift audit (03f738706 2026-12-02). | Three missed runs make the watch stale. | right |
| L-HOST-5 | egress `WINDOW`, `MAX_GAP`, `STALE`, unit | 24 h, 30 min, 15 min, 120 s every 5 min | awb/egress.py:120-122, seal/awb-egress.service:15 | The egress filter of the work user (883a012db 2026-10-11). | Stale state is reported. | right |
| L-HOST-6 | egressgrant `MAX_DAYS`, `DEFAULT_DAYS`, `MAX_GRANTS` | 30 days, 14 days, 50 | awb/egressgrant.py:43-44, :339 | Shared tools (987de97b5); his word of 2026-11-28 (9a8f71c42). | The grant ends; more grants are refused. | right |
| L-HOST-7 | cleanupdate `BOOT_TIMEOUT`, `GIT_TIMEOUT`, `APT_TIMEOUT` | 60 s, 50 s, 90 s | awb/cleanupdate.py:42-45 | The laptop's boot update (a4a1c680d). | The update is skipped. | right |
| L-HOST-8 | seal `SUDO_TIMEOUT`, `PING_TIMEOUT` | 10 s, 5 s | awb/seal.py:36-37 | Seal checks (c0b8a7b49). | The check fails. | right |

## EVENTS

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-EVENTS-1 | events `TRANSFER_HOURS` | 24 h (6 h before 2026-12-06) | awb/events.py:305 | C-26: a start with no end older than this "was killed" (983d9252d 2026-11-28). | The board and Now call a live transfer older than 6 h ended. | fixed 2026-12-06: 24 h with L-HOST-1 (the two stay equal) |
| L-EVENTS-2 | `PUSH_HOURS`, `PUSH_MAX` | 24 h, 5 mails a minute | awb/events.py:557, :559 | Q-0014 phase 2 (c2fc0389f). | An older event is never mailed; the rest wait a minute. | right |

## WINLAB

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-WINLAB-1 | `MINUTES_MAX`, broker `RUN_TIMEOUT_MAX` | 1440 min, 86400 s | awb/winlab.py:85, awb/tcp/winbroker.py:130 | The window and the longest command (fe923539a, 343b00434). | Refused. | right |
| L-WINLAB-2 | `WARN_MINUTES` | 60 min | awb/winlab.py:104 | Q-0009 warning before the end of a window (33d37865e). | A warning. | right |
| L-WINLAB-3 | `LOCK_WAIT` | 60 s | awb/winlab.py:241 | A held lock never blocks for good (63d7ebb54). | The command is refused. | right |
| L-WINLAB-4 | `RUN_TIMEOUT`, `WAIT_TIMEOUT`, `RETRIES` | 300 s, 3600 s, 3 | awb/winlabsession.py:97-108, awb/tcp/winbroker.py:129 | Defaults of run and wait (584f3f795, f62759cd6). | The command or wait ends; both take a longer value. | right |
| L-WINLAB-5 | `CHUNK_TIMEOUT`, `DIGEST_TIMEOUT`, `SEND_TIMEOUT` | 300 s, 3600 s, 120 s | awb/tcp/winbroker.py:131-132, :127 | "The SHA-256 of a file of 12 GB" (343b00434). | The transfer fails and is resumed. | right |
| L-WINLAB-6 | `EGRESS_TIMEOUT` | 150 s, broker 120 s | awb/winlab.py:773, awb/tcp/winbroker.py:109 | The egress check of the machine (9a8f71c42). | The open is refused. | right |
| L-WINLAB-7 | winlabexit `SCAN_TIMEOUT`, `PUT_AGE`, `MAX_PUTS`, broker `PATH_AGE` | 900 s, 24 h, 64, 600 s | awb/winlabexit.py:58, :53, :50, awb/tcp/winbroker.py:119 | F5 exit check (adee75a85, 9a8f71c42). | Nothing is sent; a path is checked again. | right |
| L-WINLAB-8 | `EGRESS_DAYS`, `SENT_DAYS` | 30 days, 7 days | awb/tcp/winbroker.py:479, :114 | Journal and egress stamp (9a8f71c42). | Rotation. | right |

## IMPORT

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-IMPORT-1 | import --auto unit `TimeoutStartSec`, timer | 3000 s, every 2 min | seal/setup.sh:2049, :2077 | The import of the bucket folders (32579b0c3 2026-10-22). | A pass over all projects is killed at 50 min; a killed intake is marked failed and retried. | owner: default: keep 3000 s |
| L-IMPORT-2 | `REDO_WAIT` | 1800 s | awb/importcmd.py:378 | A redo waits behind a running import (9a8f71c42). | The redo goes on to its refusal while an import can still run up to 50 min. | owner: default: keep 30 min |
| L-IMPORT-3 | extract pdf `TIMEOUT`, `DEADLINE`, `MAX_PAGE_CALLS` | 120 s a call, 600 s all pages, 100 | awb/extract/pdf.py:55-60 | Poppler bounds (c0b8a7b49). | Later pages are noted as not read: the file is incomplete. | right |
| L-IMPORT-4 | materials `--process` timeout | 900 s (120 s before 2026-12-06) | awb/tcp/web/materials_api.py:410 | The console's material import (6443dad05 2026-10-04). | "Processing timed out or stopped. Retry with a smaller supported document." | fixed 2026-12-06: 900 s, longer than the extraction of up to 600 s it wraps |
| L-IMPORT-5 | extractor input bounds | mail 200 attachments, 200 MB each, 200 messages; archive 20000 members (200 before 2026-12-10), 512 MB, a text member 16 MB, a lock file 256 KB, tool folders skipped before the count; office part 64 MB, all 256 MB; depth 3 | awb/extract/mail.py:57-60, awb/extract/archive.py:`MAX_MEMBERS`, `MAX_TOTAL_BYTES`, `MAX_MEMBER_BYTES`, `LOCK_MAX_BYTES`, awb/extract/office.py:60-61, awb/extract/__init__.py:22 | Review of 2026-09-27 (c0b8a7b49); the archive bounds raised for source packages (dev asks 2026-12-10-tcp-bqxi-17 to -20: 198 of the 200 members were .git internals). | A limit marks the file incomplete; a member listed and not copied does not. | fixed 2026-12-10 |
| L-IMPORT-6 | images `MAX_IMAGES`, `MAX_IMAGE_BYTES`, `MAX_TOTAL_IMAGE_BYTES`, `PDFIMAGES_TIMEOUT` | 200, 20 MB, 200 MB, 120 s | awb/images.py:38-50 | Review of 2026-09-27 (c0b8a7b49). | Further pictures are counted, not held. | right |
| L-IMPORT-7 | clean `MAX_LOG_BYTES`, cleanlm `DEFAULT_TIMEOUT` | 200 MB, 120 s | awb/clean.py:139, awb/cleanlm.py:55 | Laptop clean (32579b0c3, 09bb6ed35). | Refused or the local model pass is skipped. | right |
| L-IMPORT-8 | intake `MAX_PASSES` | 4 | awb/intake/engine.py:23 | The sanitiser gives up and leaves the rest to the final check (232d6f5cb). | The final check decides. | right |
| L-IMPORT-9 | wipelearn `PACK_TIMEOUT` | 900 s | awb/wipelearn.py:75 | The learning loop (c092c1b5e). | The pack is skipped. | right |
| L-IMPORT-10 | `MAX_UPLOAD`, materials `MemoryMax` | 25 MB, 768M | awb/bucket_layout.py:71, seal/web/awb-materials.service:32 | One console upload (68760a37e, 6443dad05). | Refused. | right |

## KB

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-KB-1 | kb `CLASSES` expiry | availability 30, api 180, stable 365 days | awb/kb.py:144 | Recheck periods (c0b8a7b49); since 2026-12-05 a live stable or api fact has no timer (c32c3c6af). | The fact becomes due for the recheck. | right |
| L-KB-2 | factqueue `DUE_DAYS` | 8 days | awb/factqueue.py:19 | The weekly run takes what expires before the next run plus one day (72ae40c9c). | Queues the fact. | right |
| L-KB-3 | read tier unit `TimeoutStartSec` | 1 h | seal/work-jobs/awb-kb-recheck.service:36 | The weekly read tier, Saturday 19:00 UTC (afcefa3af 2026-10-15). | A read tier with many due entries is killed at 1 h (240 calls a minute a project). The write tier has no unit. | owner: default: keep 1 h |
| L-KB-4 | recheck-watch unit, `EVERY` | 840 s every 15 min, 10 s | seal/setup.sh:1834, awb/tcp/recheckwatch.py:64 | The reaper of expired fact-check resources (40c6b92f2). | A pass is killed at 14 min; the next pass goes on. | right |
| L-KB-5 | kbpattern `LESSON_DAYS` | 90 days | awb/kbpattern.py:85 | A lesson's best-before (167c3ab47). | `find` and `list` leave it out. | right |

## DOC

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-DOC-1 | doc `PER_MINUTE`, `PER_DAY` | 60, 1000 (`doc_per_day` of paths.conf, at most 5000) | awb/tcp/doc.py:88-91 | Public documentation read by the key service (2e5a22a6b 2026-10-22). | `awb doc fetch` is refused for the rest of the minute or day. | fixed 2026-12-21 (U4, the owner's word): doubled from 30 and 500, the counts real research hit; the size caps of L-DOC-2 stay |
| L-DOC-2 | doc `TIMEOUT`, `MAX_BYTES`, `MAX_PDF_BYTES`, `PDF_TIMEOUT`, `MAX_REDIRECTS` | 30 s, 5 MB, 32 MB, 60 s, 3 | awb/tcp/doc.py:83-98 | DF and DF-PDF (2e5a22a6b, 0ee21ac51). | Refused. | right |
| L-DOC-3 | docsreport `MIRROR_MAX_DAYS`, `FETCH_SECONDS` | 14 days, 30 s | awb/tcp/docsreport.py:96, :102 | A quote comes from a fresh mirror (a3a2f44be). | The mirror is refreshed first. | right |
| L-DOC-4 | docsgithub `SECONDS`, `POST_SECONDS`; docs_review `CONFIRM_SECONDS` | 20 s, 60 s, 600 s | awb/tcp/docsgithub.py:70-71, awb/tcp/web/docs_review.py:50 | The owner console review (ec8abc54a). | The post fails; a confirmation expires. | right |
| L-DOC-5 | mirror `RN_MAX_PAGES`, `RN_MAX_SECONDS`, `GIT_TIMEOUT` | 200, 60 s, 600 s | awb/tcp/mirror.py:68, :70, :77 | K6: a hostile pager cannot run forever (27261b007). | The run stops. | right |
| L-DOC-6 | dataset `GIT_TIMEOUT`, weekly unit | 120 s, 3600 s | awb/tcp/dataset.py:1903, seal/setup.sh:1940 | The publish (32d032a68, 6dc25bcef). | The publish fails. | right |
| L-DOC-7 | platformstatus `TIMEOUT`, unit | 20 s, 90 s every 15 min | awb/tcp/platformstatus.py:41, seal/work-jobs/awb-platform-status.service:34 | B-042 (0167c7b75, 715380757). | The pull fails. | right |
| L-DOC-8 | price `MAX_AGE_DAYS`, `MAX_PAGES` | 30 days, 100 pages | awb/tcp/price.py:78, :70 | Price snapshots (c0b8a7b49). | A snapshot is too old. | right |

## WEB

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-WEB-1 | `SERIES`, `SERIES_WINDOW`, `FIRST_WAIT`, `MAX_WAIT`, `SITE_CAP`, `SITE_WINDOW` | 5 in 15 min, 15 min doubling to 24 h, 30 an hour | awb/tcp/web/gateway.py:116-121 | F4: per-user lockout (d0f6f14f6 2026-10-08). | 30 failures of anyone in an hour close every sign-in, the owner's too. | owner: default: keep |
| L-WEB-2 | `AUTHENTICATED_TIMEOUT` | 20 s for the whole body | awb/tcp/web/gateway.py:347, :1170 | n8, K17: one deadline for all reads (c9b988e9b 2026-10-17). | A body that takes longer is cut. | owner: not verified whether the tunnel buffers the body. Default: measure one 25 MB upload from his laptop, then give the upload route its own deadline if it fails |
| L-WEB-3 | `READER_TTL`, `OWNER_IDLE`, `OWNER_MAX` | 8 h, 15 min, 1 h | awb/tcp/web/gateway.py:350-352 | D-LOGIN (2b8336252, 5f25ac264). | The owner signs in again after 1 h, even when active. | owner: default: keep 1 h |
| L-WEB-4 | `UNAUTHENTICATED_TIMEOUT`, `SLOT_WAIT` | 5 s, 3 s | awb/tcp/web/gateway.py:346, :343 | The front door (c9b988e9b, 2b8336252). | 408 or busy. | right |
| L-WEB-5 | gateway upstream, tenant_api, `TTL`, `MIN_REFRESH` | 150 s, 70 s, 300 s, 30 s | awb/tcp/web/gateway.py:44, awb/tcp/web/tenant_api.py:37-51 | Backends (6443dad05). | 502 or a cached answer. | right |
| L-WEB-6 | owner-status unit, owner_actions `STALE` | 50 s every 1 min, 300 s | seal/web/awb-owner-status.service:32, awb/tcp/web/owner_actions.py:74 | The owner host (5f25ac264). | "not available yet". | right |
| L-WEB-7 | web-publish unit, `MAX_PAGE` | 150 s, 4 MB | seal/web/awb-web-publish.service:30, awb/tcp/web/publish.py:72 | T6 (2a723ecda, 407e11996). | Publish fails or refuses. | right |
| L-WEB-8 | web units `MemoryMax`, `TasksMax`, `LimitNOFILE` | 128M to 768M, 16 to 128, 1024 | seal/web/*.service | Hardening of the web side. | OOM kill or no new thread. | right |
| L-WEB-9 | `HOLDS_STALE_HOURS`, ownerwaits `STALE_HOURS`, reportcodes `STALE_HOURS` | 3 h each | awb/tcp/web/holds.py:22, awb/ownerwaits.py:54, awb/reportcodes.py:76 | Hourly writers (9a8f71c42, 9d49ae0c5, 6a689684d). | No value shown; the codes file is refused. | right |

## MISC

| Id | Limit | Value | Where | Why it exists | When it fires | Verdict |
|---|---|---|---|---|---|---|
| L-MISC-1 | tenant alias `WINDOW_DAYS` | 30 days from 2026-11-27: last day 2026-12-27 | awb/tenantname.py:17, rules/tenant-alias-window.txt:4 | B-097 tenant names tcp-NNNNN (265ff20a6 2026-11-27). | From 2026-12-28 a typed `test-NNNNN` is refused by labclient, `awb lab`, `awb cloud call`, recheck, recheck-watch, migrate-veeam and bucket-grant. Names read back from files (`stored`) stay valid. Three doc lines still name test-NNNNN. | fixed 2026-12-06 for seal/work-claude/CLAUDE.md (tcp-10491, tcp-10497, tcp-10503); the cut stays; owner: the doc lines before 2026-12-27 |
| L-MISC-2 | ledger `MAX_MINUTES` | 6000 min | awb/ledger.py:70 | One request at most (bce40a913). | Refused. | right |
| L-MISC-3 | devask `NEW_HOURS`, `LATE_DAYS` | 24 h, 3 days | awb/devask.py:24-25 | Q-0007 (f78629328, 9a8f71c42). | Shown, then "development is late". | right |
| L-MISC-4 | projects `IDLE_DAYS` | 30 days | awb/projects.py:84 | Idle project note in the hooks (c0b8a7b49). | A line. | right |
| L-MISC-5 | paste `KEEP_DAYS`, ownerwaits `KEEP_DAYS`, reportcodes `CLOSED_DAYS` | 7, 60, 30 days | awb/paste.py:44, awb/ownerwaits.py:50, awb/reportcodes.py:69 | Retention (64bf432d9, 9d49ae0c5, 2f1b3ece3). | Removal. | right |
| L-MISC-6 | ownerwait `IN_USE_HOURS`, `RUN_USED_HOURS`, `BILLED_PULL_HOURS` | 1 h, 24 h, 3 h | awb/ownerwait.py:66-67, :963 | Items of his list (9a8f71c42, 03f738706). | An item appears. | right |
| L-MISC-7 | codex `RUN_TIMEOUT`, ui `TIMEOUT` | 30 min, 2 days | awb/tcp/codex.py:44, awb/tcp/ui.py:53 | Codex and UI queue, dormant since 2026-11-19 (de05fba87, 1632e8487). | Not in use. | right |
| L-MISC-8 | owner timers | build failed 60 s, owner status mail 300 s, report-codes 15 min, kb-commit 15 min, work-update 15 min | seal/setup.sh:1691, :1774, seal/work-jobs/*.service | Short oneshots (2f1b3ece3, 626643f64). | The unit fails; the next run goes on. | right |
| L-MISC-9 | service restarts | `Restart=on-failure`, `RestartSec` 3 to 30 s | seal/*.service, seal/web/*.service | Daemons come back. | Restart. | right |
| L-MISC-10 | ownerage `DAYS`, `NEAR_DAYS`, `ANSWER_DAYS`, ownerwaits `PARK_DAYS`, ownerwait `LIST_MAX`, `MAIL_WHOLE` | 14, 14, 30, 21 days, 20 lines, 8 items | awb/ownerage.py:35, awb/ownerwaits.py:55 | His words of 2026-12-23 and 2026-12-21. The second is for owner items without a date alone. | A question leaves his list; an important one never does. | right |
| L-MISC-11 | liveres `SNAPSHOT_DAYS`, `COST_DAYS` | 7, 31 days | awb/liveres.py:30, :31 | An old snapshot or estimate says nothing of today. | The resource is not counted from it; its cost is not known. | right |

## Display and read caps

These only cut a text for display or refuse an oversize input or state file. Verdict "right" unless noted.

- awb/status.py: `HEAD_LINES` 40, `LINE_MAX` 300, `PIN_MAX_LINES` 12, `PIN_MAX_CHARS` 1500, `HISTORY` 500.
- awb/status_shape.py: `SUMMARY_MAX` 300, `GRANT_TEXT_MAX` 200, `TITLE_MAX` 120, `LIST_MAX` 200, `ASK_REOPENED_MAX` 999.
- awb/build.py: `QUEUE_MAX` 1 MB, `PROMPT_MAX` 64 KB, `ANSWER_MAX` 8 KB, `MESSAGE_MAX` 64 KB, `TITLE_MAX` 100, `CHECKS_SHOWN` 3.
- awb/build_checks.py: `LOST_SHOWN` 20, `TAIL_LINES` 60; awb/buildrun.py: `RESULT_MAX` 4 MB; awb/build_unit_side.py: `LOG_MAX` 16 MB, `LOGIN_MAX` 64 KB.
- awb/buildbudget.py: `SCAN_MAX` 256 KB, `LEDGER_MAX` 4 MB; awb/budget.py: `READ_MAX` 256 KB.
- awb/tcp/board.py: `BUILD_TSV_MAX` 256 KB, `DONE_SHOWN` 3, `CHECKS_SHOWN` 3, `RECHECK_TSV_MAX` 64 KB, `PLATFORM_TSV_MAX` 256 KB, `PLATFORM_TITLE_MAX` 100, `ENDED_HOURS` 48.
- awb/events.py: `LINE_MAX` 512, `READ_MAX` 1 MB, `RUNNING_MAX` 200, `ENDED_OK_MAX` 5, `SENT_MAX` 2000.
- awb/ownerwait.py: `TEXT_MAX` 110; awb/ownerwaits.py: `MAX_BYTES` 4 MB, `SUMMARY_MAX` 64 KB, `MAX_ENTRIES` 5000.
- awb/tcp/ownerextra.py: `IMPORTS_MAX` 5, `FEED_READ_MAX` 4 MB, `ROWS_MAX` 200, `TEXT_MAX` 200, `REQUEST_DAYS` 30, `REQUEST_ROWS` 200; awb/tcp/web/projects_api.py: `REQUEST_DAYS` 90, `REQUEST_ROWS` 100, `LIMIT` 256 KB.
- awb/tcp/web/nowhealth.py: `NOTICE_MAX` 4096, `STALE_HOURS` 24, `CACHE_SECONDS` 15, `LISTS_EVERY` 300 s; awb/tcp/web/holds.py: `HOLDS_MAX` 256 KB, `NAMES_MAX` 20.
- awb/tcp/docsreport.py: `TEXT_MAX` 4000, `TITLE_MAX` 120, `FETCH_MAX` 4 MB, `ROWS_MAX` 200; awb/tcp/docsreview.py: `COMMENT_MAX` 2000, `NOTE_MAX` 300, `FIELD_MAX` 20 000, `ISSUE_MAX` 60 000, `HISTORY_MAX` 2 MB; awb/tcp/docsgithub.py: `LINE_MAX` 4096, `ANSWER_MAX` 2 MB, `FOUND_MAX` 10.
- awb/reportcodes.py: `MAX_BYTES` 4 MB, `TEXT_MAX` 2000; awb/devask.py: `MAX_BYTES` 128 KB.
- awb/clients.py: `EVERY_HOURS` 12, `WARN_DAYS` 7, `BUILD_DAYS` 30 (the pinned build client), `TIMEOUT` 30 s per answer of a client, `STATE_MAX` 16 KB.
- awb/hostwatch.py: `ROWS_MAX` 50, `STATE_MAX` 64 KB; awb/tcp/recheckwatch.py: `STATE_MAX` 64 KB.
- awb/winlabsession.py: `PRINT_MAX` 2000, `PRINT_SIDE` 1000, `BROKER_MAX_ANSWER` 64 MB; awb/tcp/winbroker.py: `MAX_OUTPUT` 16 MB, `MAX_REQUEST` 16 MB, `MAX_CHUNK` 8 MB, `SENT_MAX` 16 MB.
- awb/tcp/keys_exchange.py: `STEM_MAX` 40, `CLASH_MAX` 99, `INDEX_MAX` 4 MB, `WEB_MAX_OBJECTS` 2000, `WEB_MAX_ROOT` 1000; awb/tcp/xchg.py: `FIND_MAX` 50.
- awb/tcp/tcp_facts_mcp.py: `MAX_HITS` 20, `MAX_SERVICE_FACTS` 10, `MAX_CHANGES` 50, `MAX_TABLE_ROWS` 20, `MAX_FILE` 64 MB, `MAX_LINE` 8 MB, `MAX_PRICE_ANSWER` 32 MB, `MAX_UPDATE_ANSWER` 1 MB, `PRICE_TIMEOUT` 30 s, `UPDATE_TIMEOUT` 5 s.
- awb/tcp/web/reader_api.py: `MAX_HITS` 30, `MAX_QUERY` 200, `MAX_PRICE_ROWS` 60; awb/tcp/web/chat_service.py: `PASSAGE` 1000, `FIND_LIMIT` 6000.
- awb/kb.py: `SIMILAR_SHOWN` 3, `MAX_STATEMENT` 2000, `MAX_LINE` 300, `MAX_FILE_BYTES` 1 MB; awb/kbfirst.py: `MAX_FACTS` 10, `MAX_CHARS` 1500, `MAX_LESSONS` 3; awb/kbimport.py: `MAX_FILE` 64 MB.
- awb/writing.py: `MAX_FILE_BYTES` 20 MB, `MAX_VOICE_CHARS` 1 000 000, `MAX_DIFF_WORDS` 20 000, `LIST_LIMIT` 60, `KEEP_LINES_SHOWN` 12.
- awb/review.py: `MAX_SENTENCE` 200, `MAX_LOWERED` 200, `MAX_READER` 200, `MAX_QUESTIONS` 20, `_MAX_MATCH_CHARS` 400 000.
- awb/ledger.py: `MAX_TEXT` 2000, `MAX_ITEM` 500, `MAX_ITEMS` 50, `MAX_FILE_BYTES` 32 MB, `TRANSCRIPT_MAX` 64 MB; awb/harvest.py, awb/lessons.py, awb/packages.py: transcript 64 MB.
- awb/pdf.py: `MAX_INPUT` 16 MB, `MAX_IMAGES` 64 MB, `MAX_LINE` 16 384; awb/pdffig.py: `MAX_PIXELS` 40 000 000; awb/pdffont.py: `MAX_FONT` 32 MB; awb/docx.py: `MAX_CELLS` 100 000; awb/xlsxlite.py: `MAX_MEMBER` 40 MB, `MAX_MEMBERS` 200, `MAX_CELLS` 400 000.
- awb/extract/office.py: `MAX_ELEMENTS` 1 000 000, `MAX_XML_DEPTH` 128, `MAX_TABLE_CELLS` 1 000 000, `MAX_TABLE_CHARS` 64 MB; awb/extract/pdf.py: `MAX_RAW_BYTES` 64 MB, `MAX_STREAMS` 5000, `MAX_OUTPUT` 64 MB; awb/extract/text.py: `MAX_BASE64_BLOCKS` 1000, `MAX_BASE64_DECODED` 10 MB.
- awb/calc.py and awb/tcp/tcp_facts_mcp.py: `MAX_EXPRESSION` 2000, `MAX_NODES` 400, `MAX_EXPONENT` 64.
- awb/lablog.py: `LIMIT` 2 MB (a log leaves git, see L-CHECK-5), `MAX_ENTRY` 1 MB, `MAX_LISTED` 100; awb/lablogscan.py: `MAX_FILE` 512 MB.
- awb/fppin.py: `MAX_BYTES` 512 MB; awb/mergedriver.py: `MAX_BYTES` 8 MB; awb/importdupes.py: `MAX_INDEX` 32 MB; awb/importfail.py: `READ_MAX` 4 MB, `FRESH_DAYS` 14; awb/ownerrun.py: `COUNTS_MAX` 12, `READ_MAX` 1 MB.
- awb/fplearn.py: `MAX_STRING` 300, `MAX_ITEMS` 200, `MAX_MONTH_BYTES` 32 MB, `CORPUS_FILE_LIMIT` 16 MB.
- awb/side.py: `MAX_BRIEF` 64 KB, `MAX_RECORD` 1 MB, `MAX_RESULT` 8 MB; awb/devnote.py: `MAX_TITLE` 120, `MAX_TEXT` 64 KB; awb/career.py: `MAX_TEXT` 600.
- awb/tcp/pricebook.py: `MAX_LINES` 120, `MAX_SPEC_BYTES` 1 MB, `MAX_BOOK_BYTES` 16 MB; awb/tcp/migrate.py: `MAX_ROWS` 5000; awb/tcp/kitbucket.py: `MAX_KITS` 100; awb/tcp/bucketgrant.py: `MAX_GRANTS` 200.
- awb/tcp/mirror.py: `RN_MAX_BYTES` 2 MB, `RN_MAX_NOTES` 100; awb/tcp/refresh.py: `RN_LIMIT` 15, `RN_SHOWN` 80, `MAX_INPUT` 8 MB; awb/tcp/platformstatus.py: `MAX_BYTES` 2 MB.
- awb/tcp/labadmin.py: `MAX_BODY` 256 KB, `MAX_TEXT` 1 MB, `NOTE_MAX` 200, `REASON_MAX` 200; awb/labruns.py: `ANSWER_FILES_MAX` 400, `ANSWER_FILE_BYTES` 2 MB, `ANSWER_MAX` 10; awb/labclient.py: `MAX_FILE` 1 MB, `WINPASS_KEY_MAX` 16 KB.
- awb/tcp/web/gateway.py: `MAX_BODY` 16 KB, `MAX_RESPONSE` 12 MB, `LOG_MAX` 2 MB, `WAITS_KEPT` 2048; awb/tcp/web/owner_actions.py: `MAX_STATUS` 256 KB; awb/tcp/web/docs_review.py: `BODY_MAX` 128 KB; awb/tcp/web/wipe_review.py: `MAX_IDS` 500.
