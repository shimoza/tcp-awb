---
name: test-tenant
description: Work on the TCP test tenants - see what runs, ran or was created for a project, call the TCP API through the key service (read or build) and tag new lab resources so they are tracked
---

# Test tenants

The Workbench keeps a daily snapshot of the servers, disks and elastic IPs of every test tenant and a history of
what appeared, changed and went.

- Every tenant and what runs there now: `awb tenant list`
- One tenant now, oldest first, with age, project, expiry and flags: `awb tenant now ALIAS`
- What happened and when: `awb tenant history ALIAS [--project tcp-xxxx] [--since YYYY-MM-DD]`
- What ran on a day: `awb tenant at ALIAS YYYY-MM-DD`
- Everything a project ran on every tenant: `awb tenant project tcp-xxxx`

## Calling the TCP API

You never hold a key. The key service of the owner signs every call:

- The tenants, their key roles and the names of their secrets: `awb cloud tenants`
- Look: `awb cloud call GET vpc "/v1/{project_id}/vpcs" --tenant ALIAS`
- A Terraform folder: `awb lab run terraform check DIR` first, it names every finding of the folder at once.
- Wait for a state, never a sleep loop: `awb cloud wait ecs "/v1/{project_id}/cloudservers/ID" --tenant ALIAS
  --until server.status=ACTIVE` (or `--gone` for a delete), as a background command for a long wait.
  Pods of the run's own cluster: `--ready N|all --cluster ID`. A console line: `awb lab console NAME --until TEXT`.
- Before a lab: `awb projects preflight CODE --login`. In a lab run at each step: `awb lab run progress STEP OF --next MINUTES`.
- Build: `awb cloud call POST ecs "/v1/{project_id}/cloudservers" --tenant ALIAS --role lab --body server.json`.
  A write runs for the project of the working folder and needs an active project code.
- A password goes into a body only as the whole value of a password field: `{"admin_pass": "{{secret:NAME}}"}`.
  The answer comes back with every key and secret taken out.
- List every resource you create in RESOURCES.md with its id, type, region, expiry and state, as live only after
  a 2xx answer. Exit 2 (refused) or 1 (another HTTP status) made nothing: the command writes the `not created`
  row itself. Say the refusal in STATE.md and stop the step that needs the resource; never go on as if it existed.
- OBS tags and lifecycle rules: send `{"Tagging": {"TagSet": {"Tag": [{"Key": "awb-project", "Value": "tcp-xxxx"}]}}}`
  with `--query tagging=`; the key service sends it as XML with the Content-MD5 OBS requires.
- What you learn live (a call that behaves unlike the docs, a limit, an error and its fix) goes into the knowledge
  base at once: `awb kb add --grade live --class api --source "live call on ALIAS, project tcp-xxxx, DATE" ...`.
  A fact never holds the real name of a server, bucket, host, user, domain, tag value or project. Write the
  shape: `NAME-WITH-HYPHENS`, `ecs-example`, `bucket-example`, `example.com`, `<name>`. The same for the source
  line: the tenant alias and the date, no resource name, no file name.

## Lab recipes

A live check that a recipe covers runs in one command, with its evidence and its teardown, and like every lab run
only on his word ('прогони', 'run'):

- The recipes and their question: `awb lab list`. The calls one would make, no call made: `awb lab dry-run RECIPE`.
- Run it as a background command (it takes minutes): `awb lab run RECIPE --project tcp-xxxx --tenant ALIAS
  [--param K=V]...`. It tags and records every resource, always tears down and proves each resource gone.
- Read the evidence it names under `evidence/`. When every check passed it prints a ready `awb kb add` line: run it.
- Exit 4 means a resource is left live: tell the owner in one line, its row in RESOURCES.md says what to delete.
- A step marked "to confirm live" was not proven by a live call before: say in the evidence which ones held.

## The verdict before any delete

His rule of 2026-12-18: a lab run is set up, checked and judged before anything is deleted. Build the test plan from
each question of the customer before the first create; the run is done only when every part of the customer's own
question has a result. Write
`notes/lab-runs/<run>.verdict.md` (what was tested, the result of each case, one line `Verdict: ...`; a setup that
failed is a verdict too), tell him the verdict in chat and keep the resources until he says to delete. Then
`awb lab run end --owner-word "his words"`. A recipe run (`awb lab run RECIPE`) prints its checks before its own
teardown and is not held.

## A lab run that backs an answer

The owner's rule of 2026-12-02: the resources of a lab run that backs a customer answer stay until he has checked
the answer (mail or deliverable) and says so. No teardown right after the test. Link the open run to the answer with
`awb lab run answer deliverables/FILE`; a file under `deliverables/` or `reviews/` that cites the run id links it too.
`awb lab run end` refuses while the answer is not checked; after his check end it with
`awb lab run end --owner-word "his words"`. The key service's cost guard still ends a run that holds the tenant key,
and after 15 days the hold lapses and the run is ended as any other.

## Tags

Every resource you create for a project carries two tags: `awb-project` with the project code (tcp-xxxx) and
`awb-expiry` with an ISO date. A resource without them shows up as "no project" and is the first one to ask about.
On a customer tenant (granted to your project, write mode) nothing may show the tool or a project code: the key
service sets `purpose=migration` and `expiry` instead and refuses a name, description, tag or bucket that holds `awb`
or a code. Name things there neutrally (`migr-helper`); the grant and the lab run record say whose they are.
Snapshots are taken on the owner side with a read-only key; ask the owner when the last one is old.
