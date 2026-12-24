# The knowledge as a dataset

How the knowledge base leaves as the public dataset TCP Facts. Back to the [README](../README.md).

## The knowledge as a dataset

The knowledge base of TCP facts is not part of this repository. It leaves as the dataset "TCP Facts", built in one
command and again at the end of every refresh:

```bash
awb dataset build
```

That writes `~/tcp-shared/datasets/tcp-facts-<date>/`, its zip and `tcp-facts-<date>.mcpb` (the one-click extension for Claude Desktop): `facts.md` with every fact on one line, grouped
by topic and small enough for one chat, one file per topic under `topics/`, `facts.jsonl` with the metadata, the
list of orderable services, a `PROMPT.md` and a `HOW-TO.pdf`. A fact leaves the dataset only when something invalidates it (retired or superseded, refuted by a recheck, a service the service description no longer offers), never for its date: an expired fact stays, marked `recheck due` with its check date in `facts.md` and counted in the freshness line of the README. A contract fact whose source cites the current revision of the service description (or cites none and was checked on or after it) is not due for its date while that revision is current; a new revision requests its recheck. Source notes of the import of 2026-10-20 leave as "earlier private knowledge base", not "old setup". Every fact carries its validation level, from its grade, its check block and its check date alone: V4 kept live (a live fact whose read or write block the weekly recheck takes), V3 live, V2 contract, V1 docs and V0 recheck due (past its check date). It is `level` in `facts.jsonl`, `(KB-XXXX, V3 live, checked DATE)` in `facts.md` and `topics/`, the counts in `MANIFEST.json` and the table "Validation levels" in the README, PROMPT.md and HOW-TO.pdf, two plain lines per level with its count. No level stands for a confirmation from outside. Two facts that say different things and were linked with `awb kb conflict` (server 1.6) leave linked when both leave: `conflicts` (`[{"id", "kind", "since"}]`) and `conflicts_with` (the ids) in `facts.jsonl` on both facts, `; conflicts with KB-XXXX, KIND` inside the parenthesis of each line in `facts.md` and `topics/`; a link to a fact that stays out goes. The dataset holds no price list (no `prices/` folder, no
price file in `MANIFEST.json`): prices come live from the public price API with `--live` of the MCP server. Every text file
opens with the rules for the assistant that reads it, so a person attaches `facts.md` to ChatGPT, Claude or a local
model and types `Use the attached TCP Facts. Answer: <question>`. The dataset carries a best-before date of 30 days. Its README, PROMPT.md and HOW-TO.pdf warn against customer data in prompts to a public model.
The README opens as the TCP Facts MCP server (server 1.3, the owner's yes of 2026-12-04): the title "TCP Facts:
unofficial T Cloud Public MCP server" (his wish of the same day, so that a search for those words finds it; the
package description and the bundle say "T Cloud Public (TCP) MCP server" and carry the keywords tcp, t-cloud-public,
mcp and mcp-server), one paragraph
with the number of facts and the date of the build, the unofficial statement, three install lines (the one-click
`tcp-facts.mcpb`, `claude mcp add tcp-facts -- uvx --from git+https://github.com/shimoza/tcp-facts tcp-facts-mcp`,
`uvx` in any other client) and the security lines (read-only, no key, no account, no telemetry, no network without
`--live` or `--check-update`, one file of standard library only, where the sha256 of a download is). Then "What this proves"
(the facts, the facts tested live, the services and the weekly releases, counted from the date tags of the local
clone, each with the jq or gh command that checks it), one example fact, one freshness line (the facts with a recheck
due and the jq command that lists them, the facts with a weekly automated check, level V4, and the check periods of
the rest), the release date and the licence line. After them comes "No MCP client?" with the way to attach
`facts.md`. It holds no table of fact ids, names only files of the repository
and calls `MANIFEST.json`, `HOW-TO.pdf` and the `.mcpb` release assets. `STATS.json` (B-114), written beside
`facts.jsonl` and published with it, holds those numbers (release date, facts, facts tested live, services covered and
orderable, facts with a weekly automated check, facts whose recheck is due, the licence of data and code), each with
`counted_by`, the command that counts it again; the README reads its numbers from the same values. The facts are CC BY 4.0; `tcp_facts_mcp.py`
carries an Apache-2.0 header and every build carries `LICENSE-CODE`, the Apache License 2.0 of this repository.
Every build also carries `pyproject.toml` (the package `tcp-facts-mcp` with the command of the same name, version
the date as `2026.12.2`, no dependency, the folder itself as the package `tcp_facts` so the installed file finds
`facts.jsonl` and `services.md` beside it) and `.github/ISSUE_TEMPLATE/wrong-fact.yml`, the issue form "Report a
wrong fact" that asks for the fact id. Both go into the public repository with the put, which also sets the
description of the repository (`gh repo edit --description`, a failure is reported and does not stop the release).
Its README, PROMPT.md and HOW-TO.pdf also carry "What the facts cover", counted from the facts at each build: how
many orderable services per section of the service description have a plain fact that says what the service is and
does (a statement that opens with the service's name), the requirement areas (facts that open with "T Cloud Public
(TCP)" and a verb, each with its id), an example of checking a requirement and citing the fact id, and the contract
matters the dataset never holds (certificates and attestations, SLA values, support hours and response times, prices
and subcontractors as commitments), then how many facts name a certificate or an attestation as a public source lists
it and in which topics.
How much the dataset helps a model is measured with the evaluation set in `eval/tcp-facts/` (50 questions with expected
answers and fact ids, a scorer and a runner that asks a model with and without the facts; see its README).
The files and the PDF metadata say who compiled them: `TCP Facts, github.com/shimoza/tcp-facts`, never a person.
Its README, PROMPT.md and HOW-TO.pdf also say where the facts come from: how many documentation facts come from the
repositories of the GitHub organisation opentelekomcloud-docs (Apache License 2.0, with an attribution line in the
licence section), that the documentation website is not crawled, that no community portal or internal
documentation is used and that the live checks ran on the compiler's own test tenants.
Its README and PROMPT.md carry the section "MCP clients" with the configurations of the next part, HOW-TO.pdf the same.
Before a release the owner reads what changed: `awb kb review` lists every fact of the built folder that was added,
amended (statement, source or grade) or retired since the last release, with its id, grade, check date, source and
statement, compared with `RELEASED.jsonl` beside the folders (the `facts.jsonl` of the last release, written by every
put). It writes `tcp-facts-<date>.review.json` beside the folder with the sha256 of the facts and of every release
asset (the zip, `HOW-TO.pdf`, `MANIFEST.json`, the `.mcpb` and its copy `tcp-facts.mcpb`, K3 of the review of 2026-10-20). `awb dataset put` refuses a folder without
that mark, with a mark of other facts or assets (a build after the review) or of another release, in one line that names the
command. So a fact a session planted with a fabricated source is read by a person before it reaches the public
dataset (G6 of the threat model). `awb kb review` is refused for the work user, and the mark and `RELEASED.jsonl`
count only when they are no link, belong to you and are writable by nobody else; the mark must name its own folder
(K2 of the review of 2026-10-20). Both are written as new files of mode 0644, never through a link.
Every build writes `CHANGES.jsonl` (server 1.4): one first line that says from which release on the file knows the
changes, then one line per fact added, amended (statement or grade changed, with `old_statement` or `old_grade`) and
retired (with its last statement), each with the release and the release before it. The rows of the build are
computed against `RELEASED.jsonl`; the rows of earlier releases are carried on from `RELEASED-CHANGES.jsonl` beside
the folders (the `CHANGES.jsonl` of the last release, written by every put with `RELEASED.jsonl`), for 400 days. A
fact whose source alone changed is not in it. The build reads both files as plain inputs, so `awb dataset put`
computes the file again from the owner's own copies (no link, yours, writable by nobody else) and refuses a folder
whose `CHANGES.jsonl` differs: a changelog written by hand never leaves.

A source line and a "tried" line leave without the places of the compiler's own machine (server 1.4): a folder of
evidence with the files listed after it, the id of a lab run, a note, a home folder and a project folder are taken
out, a mirror keeps its date. A line that loses a place and holds no date gets the check date, a line that was
only a place becomes "live call on a TCP test tenant, DATE" for a live fact and "checked DATE" for another. The
source of a live fact that carries a project or customer code (a harvested fact: "live read on CUST-XXXX tenant,
tcp-xxxx, DATE") leaves as "live read on a customer tenant, DATE" or "live read on a test tenant, DATE"; the
knowledge base keeps the code, and a code in the statement or in a tried text still keeps the fact in. The
build proves the rewrite on planted text first. A statement is never rewritten: the build refuses a fact whose
statement or scope names such a place, with the id and the field and without the value, and it refuses a folder in
which any text file still holds one. Public paths (a page of the docs mirror, an API path, a file of a public
repository, a path inside a guest) stay.

`awb dataset put` sends the zip, the PDF and the manifest into the owner's bucket. With `--github` it also puts the
files and the build's README.md into the root of the public repository
[shimoza/tcp-facts](https://github.com/shimoza/tcp-facts), so the root README is never written by hand; LICENSE
stays as the repository has it. It commits them
as the GitHub account, tags the date and makes a release of it with the zip, the PDF, the manifest, the `.mcpb` and `tcp-facts.mcpb`. The files are
scanned for a person and a registered name first, and a hit refuses the put.
Every git call on the clone (`~/tcp-shared/datasets/tcp-facts.git`) names that path in `-c safe.directory=`, so
your put needs no global git setting. Every git and gh call sets `core.hooksPath=/dev/null`, `core.fsmonitor=false`
and `gpg.ssh.program=ssh-keygen` through `GIT_CONFIG_COUNT` (the scope of `git -c`), so no setting in the clone runs a program as you (K1 of the review of 2026-10-20). The
put refuses a clone that is not yours alone: the clone, its `.git` or anything in `.git` owned by another user, a
link or writable by group or others. Remove such a clone; the next put clones it again (git runs with umask 022).
`--github-only` does the GitHub part alone, without the bucket and without calling the key service.
Once a week this runs by itself: `awb-dataset-weekly.timer` starts `awb dataset weekly` as you every Monday 06:00
UTC (07:00 Berlin in winter), after the read tier of the fact-check on Saturday 19:00 UTC. It runs `awb dataset
build`, `awb kb review` (your mark, refused for the work user as before) and `awb dataset put --github`, each step
only after the one before succeeded, so a failed step publishes nothing after it and the put keeps all its checks.
Before that, `awb-refresh-weekly.timer` runs `awb refresh weekly` as you every Saturday 17:00 UTC, so the read
tier of 19:00 takes what the refresh requested; its failure shows as `refresh: weekly run failed: <reason>`.
A failure shows in `awb owner status` as `dataset: weekly publish failed: <step>: <reason>` until a publish succeeds;
a success is the line `dataset tcp-facts-<date>: N added, M amended, K retired` in the 08:00 mail.
The release notes say what is new since the previous release: the facts added, amended (same id, changed statement
or source) and retired, compared by id with the `facts.jsonl` of the previous release tag in the local clone, and the
requirement areas and service sections the added facts touch. The first release has no such part.
The release notes list the sha256 of the zip, the PDF and the manifest, one line each. A recipient
saves the lines as `SHA256SUMS` next to the downloads and runs `sha256sum -c SHA256SUMS`; every file must say `OK`.

### Signing a release

With `dataset_sign = yes` and `dataset_sign_key = <path of an ssh key>` in the host file, `awb dataset put --github`
signs the release: it writes `SHA256SUMS` (one line per asset: the zip, `HOW-TO.pdf`, `MANIFEST.json`, the
`.mcpb` and `tcp-facts.mcpb`) into the release folder, signs it with `ssh-keygen -Y sign -n file` into `SHA256SUMS.sig`, makes the tag with
`git tag -s` (`gpg.format ssh`, `user.signingkey` the key) and uploads both files as release assets. It signs
only the sums the review pinned: an asset that changed since refuses the put before anything is signed, and
`SHA256SUMS` is written as a new file, never through a link. Build the folder
with the same setting: the how-to, the README of the dataset and the release notes then carry "Check a download":

```bash
sha256sum -c SHA256SUMS
ssh-keygen -Y verify -f allowed_signers -I <identity> -n file -s SHA256SUMS.sig < SHA256SUMS
```

`dataset_sign_identity` names the identity (default `TCP Facts`) and `dataset_sign_allowed_signers` the file a reader
passes to `-f` (default `allowed_signers`). A put with `dataset_sign = yes` and no key is refused. Without
`dataset_sign` nothing of this runs and the block is not written.

### The dataset as an MCP server

Every build carries `tcp_facts_mcp.py`, in the zip, in the `.mcpb` and in the root of the public repository. The template is
`awb/tcp/tcp_facts_mcp.py`. It is a read-only MCP server over the files beside it: one Python file, standard library
only, Python 3.10 or newer, JSON-RPC 2.0 over stdio. It speaks the Model Context Protocol revision 2026-07-28
(`server/discover`, the version in the `_meta` of each request, no handshake) and the handshake revisions 2025-11-25
to 2024-11-05. Its tools carry a title and read-only annotations. It has eleven tools (server 1.6):

- `tcp_facts_search`: the facts ranked by word overlap, filtered by tag, grade or a minimum validation level
  (`min_level`, V0 to V4), at most 20, each with its id, level, grade, check date, source, expiry and a ready
  citation line such as `(KB-232P, V4 kept live, checked 2026-07-19, TCP Facts 2026-12-02)`. A fact linked as
  conflicting comes with the other fact of the link, the live fact first (then the higher level, then the newer
  check), also when the other one was not found by the words or the filters (`shown_with`)
- `tcp_fact_get`: one fact by its id with every field of `facts.jsonl`, its citation line and a link to the issue
  form filled with its id; an id the dataset does not hold is answered with `found: false`. A linked fact shows the
  other fact of each link with its kind, date and citation line
- `tcp_service_check`: offered or not, from `services.md`, with the revision of the service description. An offered
  service comes with the checked facts behind it (a fact whose tag is a name of the service or whose statement
  names it in full), the highest validation level first, at most 10 with the count of all. A name of AWS or Azure
  or a German term is answered with `offered: "alias"`, the TCP service of the same purpose and its facts
- `tcp_facts_changes`: the facts added, amended and retired in the releases after a date (`since`), from
  `CHANGES.jsonl`, the newest first, at most 50 with the counts of all, filtered by `change` or `tag`; an amended
  and a retired fact carry the old statement, and a date before the changelog began is said, never guessed
- `tcp_flavor_find`: the flavors of `flavors.jsonl` of one service (`ecs` by default or `rds` with `engine`
  mysql, postgresql or sqlserver) by name (a `*` at the end is a prefix), family, region, availability zone and its
  state (`az` with `az_state` normal, sellout, abandon or any; `az` alone asks for normal, orderable on the day of
  the capture), vCPU, RAM in GiB (each exact or as a range), GPU (yes, no or a model text), at most 20 with the
  count of all. A row from the price list shows that the flavor is priced in the region, not that it can be ordered
- `tcp_flavor_compare`: two flavors of one service (`ecs` or `rds`) side by side with an optional region and the
  fields in which they differ; a flavor of the other service is named as such
- `tcp_availability`: is a service offered in a region, from `availability.jsonl`: yes or no only from a row with
  its source, check date and facts, otherwise `unknown`. A name of AWS or Azure or a German term is led to the TCP
  service through `aliases.json` and the answer says so
- `tcp_service_map`: the TCP service for an AWS or Azure service, from `mapping.jsonl`, with the fit (same, close,
  partly, none), the note, the gap, `lowered_from` when the build lowered the fit and `facts_waiting`, the cited
  facts that wait for a recheck (V0). A mapping is a judgement, not a promise
- `tcp_conflicts`: the open conflicts, the newest link first, at most 50 with the count of all, optionally only
  those of a `service` (a tag or a name in a statement; an AWS, Azure or German name also as its TCP service). Each
  pair carries its kind (`docs-vs-live`, `price-vs-sd`, `old-vs-new`), the date the link was set and both facts
  with their citation lines, the live fact first. A link comes from `awb kb conflict`, is open while both facts are
  in the dataset and does not say which one holds
- `tcp_price_find`: price rows of `eu-de` or `eu-nl` from the public price API, only with `--live` and a service
  short name, no credentials needed; every row carries its fetch time and the address of the price API
- `tcp_calculate`: exact decimal arithmetic with hours as the unit (a month is 730 h, as the price calculator counts it)

The four table tools answer from the rows only. Every row comes with its facts as citation lines, its source and
its check date, and every answer with its note. No row is `unknown`, never a guess, and a build without a table
answers that it carries none. No price is in any table.

It has four prompts (`prompts/list`, `prompts/get`), which a client shows as commands: `check_requirements` (a
requirement list, one verdict per requirement with the facts that back it), `is_offered` (a service or a function),
`size_and_price` (a setup sized from the facts, priced live and summed with `tcp_calculate`) and `what_changed` (the
changes since a date). A prompt is a text that tells the assistant which tools to call and how to answer; an
argument is put into it as typed and the server runs no model. Its resources (`resources/list`, `resources/read`)
are `services.md`, every `topics/<topic>.md`, `STATS.json`, `CHANGES.jsonl` and the three tables (`flavors.jsonl`,
`availability.jsonl`, `mapping.jsonl`) under `tcp-facts://dataset/<file>`:
only an address of the list is read, so no path of the client is opened.

Other names (item 10): `aliases.json` of the build holds names of AWS and Azure services, German terms and common
terms, each with the TCP service of the same purpose. The source is `rules/dataset-aliases.tsv` (alias, origin,
service, optionally the word the search adds), public product names and dictionary words only. The build leaves
out a line whose service is not orderable and one whose alias is itself a name of a TCP service. A search that
names an alias (with or without the provider in front, umlauts written either way) also looks for the short name
of that service, a little heavier than the heaviest word typed, so `S3` finds the OBS facts before the facts of
the ECS flavor family s3, and the answer says which alias it took. An alias is a pointer for the search, never a
statement that two services behave the same; the mapping with a fit grade is another piece of work.

Every answer carries the dataset date, its age in days, the best-before date and the rule "answer from these facts,
cite the id, say when no fact covers it". From 21 days on it carries a warning with the address of the newest
release, after the best-before date the warning to take a fresh copy first. An answer that cites a fact carries the
link to the issue form. The server reads no file outside its dataset folder (`--data`, default the folder the file
lies in), opens no connection without `--live` or `--check-update`, writes nothing and reads no input line longer than 8 MiB (it answers a parse error and goes on). With `--live` it reads at most 32 MiB of the price API answer.
With `--check-update` it asks GitHub once per start, at the first answer, for the newest release
(`api.github.com/repos/shimoza/tcp-facts/releases/latest`, 5 seconds, at most 1 MiB), reads the tag when it is a date
and says in every answer whether a newer dataset exists; it never downloads one. `--update-api` names another
address. The environment variables `TCP_FACTS_LIVE` and `TCP_FACTS_CHECK_UPDATE` (true, 1, yes or on) switch the two
on as the flags do. Both calls use the proxy of `HTTPS_PROXY`, `HTTP_PROXY` and `NO_PROXY`. The build refuses a
server whose switches, warning age or issue form address differ from what the README and the bundle name.

**One line, with uv or pipx.** `uvx --from git+https://github.com/shimoza/tcp-facts tcp-facts-mcp` and `pipx run
--spec git+https://github.com/shimoza/tcp-facts tcp-facts-mcp` install the server with its data from the public
repository by the `pyproject.toml` of the build; `@<date>` after the address pins a release. Both were run on
2026-12-04 from a git repository made of a built folder (uv 0.13.12, pipx 1.19.2 and pip into a clean venv). The
address on GitHub works from the first release that carries `pyproject.toml`.

**Claude Desktop, one click.** Every build also writes `tcp-facts-<date>.mcpb` beside the zip: an MCP Bundle (a zip
with a `manifest.json`, an `icon.png`, the server file and the data files of that build, written for manifest version 0.3; the licence there is the SPDX id `CC-BY-4.0`). `awb
dataset put --github` uploads it as a release asset next to the zip, with a copy of the same bytes under the stable
name `tcp-facts.mcpb` (written into the folder by the build; the put refuses a copy that differs). So
https://github.com/shimoza/tcp-facts/releases/latest/download/tcp-facts.mcpb is always the newest bundle: the public
README names that link right under its disclaimer and again in its "MCP clients" part, and so does `HOW-TO.pdf`.
Download it and open it (double click, or drag it into Settings, Extensions). Claude Desktop shows the extension with its eleven tools; press
Install. It needs Python 3.10 or newer on the machine. The manifest has two settings of the user (`user_config`),
"Live prices" and "Check for a newer dataset", both booleans and off by default; they reach the server as
`TCP_FACTS_LIVE` and `TCP_FACTS_CHECK_UPDATE` (`env` of `mcp_config`, also in the Windows override). A new build is a new file: install it over the old one. The
bundle can be checked with `npx @anthropic-ai/mcpb validate manifest.json` inside the unpacked file.

**By hand, in any client.** Unpack the zip, then add the server to the client. Replace `/path/to/tcp-facts` with the
unpacked folder.

Claude Desktop, in `claude_desktop_config.json`:

```json
{"mcpServers": {"tcp-facts": {"command": "python3", "args": ["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}
```

Claude Code:

```bash
claude mcp add tcp-facts -- python3 /path/to/tcp-facts/tcp_facts_mcp.py
```

VS Code (and GitHub Copilot in it), in `.vscode/mcp.json`:

```json
{"servers": {"tcp-facts": {"type": "stdio", "command": "python3", "args": ["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}
```

Add `"--live"` to the arguments for live prices and `"--check-update"` for the update check. Claude Desktop opens its file under Settings, Developer, Edit Config
and loads a change only after a full quit and start. Give the path in full. On Windows the command is `python` or `py`.
In the JSON every backslash of a path is written twice.

A team that builds its own tools can take the facts alone:

```bash
awb kb export --out tcp-facts.jsonl
```

One JSON object per line:

```json
{"id": "KB-XXXX", "scope": "tcp", "statement": "...", "grade": "live", "checked": "2026-09-25",
 "expires": "2027-03-24", "expired": false, "class": "api", "tags": ["ecs"], "source": "...",
 "negative": false, "tried": []}
```

By default the export carries `live`, `contract` and `docs` facts only. Statements of the product team (`said`) may
be confidential and need a clearance first (`--grade said`). Assumptions stay out. Retired facts never leave and
expired ones only on request (`--include-expired`, marked `"expired": true`). Every entry passes the name check once
more before it is written. That check lets a registered form pass only inside the full name of a service of
`rules/services.tsv`, written as the service description writes it: a service named like a customer stays a fact
and the same word anywhere else still withholds the entry. The intake and the exit check of the push keep the plain check.

A fact with the name of a resource of a tenant (a server, a VPC, a bucket, a key pair) stays too, counted as
`resource name`: the names come from the lab run logs (`awb lab names collect`, `awb/labnames.py`), and what TCP itself names (flavors,
public images, regions) stands in `rules/platform-names.txt`. A recorded name with a part no word list knows is found
also with another dash, with its parts written together, with another number at its end, as the host beside it
(`web01` recorded, `web02` written) and as the first parts of the name up to a part of five letters or more that no
word list knows; a part of three or four letters alone opens no such series, since it would hold hundreds of facts that name no resource. A project code inside a longer token withholds the fact,
and in a source line the alias of a customer key is written as "a customer tenant".

Before each build the last release is read again (`RELEASED.jsonl` and `RELEASED-CHANGES.jsonl`) with the register of
today. A registered name, a person, a secret or a home path in it stops the build with `public-leak`, the file, the line and
the fact id, never the value, and the owner gets a mail. A fact that was public and is withheld now is named with its
reason in the line `PUBLIC BEFORE, WITHHELD NOW` and in a mail. `CHANGES.jsonl` lists it as retired with
`"withdrawn": true` and without its old text, so the changelog does not publish it again.

A dataset ages. Facts about availability, stock, flavor lists and quotas expire after the days of their class (30 for
availability). A live fact of the class stable or api that is no negative has `"expires": "none"`: it holds until a reason
for a recheck appears (a release note, a changed section of the service description, a changed docs page, a refute or
a contradiction a project reported). Use the `checked` and `expires` fields. Take a fresh export rather than an old
one.

## Tables beside the facts

Statements cannot be compared, a table can. Two modules build three tables from the same inputs as the dataset
build (the public facts, the price snapshots and the service description check). Since server 1.5 `awb dataset
build` writes them into every build (the folder, the zip, the `.mcpb`, the package, `MANIFEST.json`, `SHA256SUMS`
and the public repository), prints their counts and what was left out and why, and puts `flavors_rows`,
`availability_rows` and `mapping_rows` into `STATS.json`, each with the jq command that counts it again. A table
that cannot be built (a row without a source, a hand-kept line that does not read) refuses the whole build. `awb
dataset put --github` refuses a folder built before 1.5, because it has no tables: build again first.

- `awb/tcp/factsflavors.py` makes `flavors.jsonl` (flavor, service `ecs` or `rds`, family, vCPU, RAM, GPU, region,
  zone states with `az_captured`, check date, source, fact ids; an RDS row also engine, versions and instance mode)
  and `availability.jsonl` (service, region, offered yes or no, check date, source, fact ids). A row without a live
  source or a fact is not written. A price list row shows that a flavor is priced, not that it can be ordered. Zone
  states come only from a captured flavor list (`awb dataset flavors`, `awb/tcp/flavorcapture.py`): normal, sellout
  (sold out) and abandon (not offered); a zone the ECS zone field does not name takes the state of the whole
  flavor. An RDS row comes only from a captured RDS flavor list; when two versions give a zone two states it keeps
  the worse one and when they give two sizes it is left out. A region row says yes only with price records
  of that region or a hand-kept row of `rules/facts-availability.tsv` whose facts name the service and the region.
- `awb/tcp/factsmapping.py` makes `mapping.jsonl` from `rules/facts-mapping.tsv`: one row per AWS or Azure service
  with the TCP service or none, a fit (same, close, partly, none), a note, the gap and the fact ids. The build
  lowers a fit whose proof is missing to partly and drops a row whose facts left the dataset.
- The functions `flavor_find`, `flavor_compare`, `availability` and `service_map` answer from the rows only: no
  row is "unknown", never a guess. Each module marks them as its query part. The server is one file without an
  import of the Workbench, so it carries a copy of both parts word for word, and a test compares the copies with
  the modules.
- Zone states need a captured flavor list under `flavors/tcp/<region>/<date>.json` of the shared folder. No capture
  job exists yet, so the rows carry no zone states today.
