<h1 align="center">Architect Workbench</h1>

> **Unofficial and independent.** Not a product of, and not endorsed by, T-Systems or Deutsche Telekom; it speaks for nobody but its author. Built only from public sources (the public documentation, the public service description, the public price API) and own live checks on TCP, with respect for robots.txt and the terms of those sources. No customer data and no confidential information. No warranty: the provider's contract documents are binding.

<p align="center"><b>A harness for cloud architecture work on T Cloud Public (TCP)</b></p>

<p align="center">
  <img alt="Unofficial" src="https://img.shields.io/badge/Status-Unofficial-c64a3d">
  <a href="INSTALL.md"><img alt="Install: INSTALL.md" src="https://img.shields.io/badge/Install-INSTALL.md-2f6fd1?logo=linux&logoColor=white"></a>
  <a href="COMMANDS.md"><img alt="Commands: COMMANDS.md" src="https://img.shields.io/badge/Commands-COMMANDS.md-c64a3d?logo=gnubash&logoColor=white"></a>
  <a href="https://github.com/shimoza/tcp-facts"><img alt="Dataset: TCP Facts" src="https://img.shields.io/badge/Dataset-TCP_Facts-e0b43a?logo=github&logoColor=white"></a>
  <a href="docs/install.md#as-a-plugin-for-claude-code"><img alt="Plugin: awb@tcp-awb" src="https://img.shields.io/badge/Plugin-awb%40tcp--awb-8a63b8?logo=anthropic&logoColor=white"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/License-Apache_2.0-3f9d5a?logo=apache&logoColor=white"></a>
</p>


## What it is and why

An AI assistant writes a fluent answer about a cloud platform whether or not it knows the platform. For architecture
work that is not good enough: a limit that changed last month, a price from memory or a customer name in a prompt
costs a customer's trust. The Workbench is a harness around the assistant (Claude Code) for work on T Cloud Public
(TCP). The model reasons and writes; the Workbench decides what it may use and checks what it hands out. Answers
come from checked facts with a source and a check date, prices come live from the public price API, arithmetic is
exact, a claim about behaviour is tested on a real test tenant and a text is reviewed before it leaves. A customer
appears only as a code (`CUST-Q7M4`). Most of it is not tied to one cloud; the facts, prices and API details are for
TCP.

## The design in one picture

```mermaid
flowchart LR
  Material["Customer material"] --> Entry["Entry check, owner side<br/>awb import: names and secrets out,<br/>codes in"]
  Entry --> Session
  subgraph Work ["Work user: one folder and one session per project"]
    Session["Project session (Claude Code)<br/>seven hooks, tool guard,<br/>egress filter"]
    KB[("Knowledge base<br/>checked facts")]
    Session --> KB
  end
  subgraph Owner ["Owner side: closed to every session"]
    Vault[("Vault daemon<br/>register of names")]
    Keys["Key service<br/>tenant keys in memory"]
  end
  Entry --> Vault
  Session -- "is a name in this text? yes or no" --> Vault
  Session -- "signed calls, never a key" --> Keys
  Keys --> Tenants[("TCP test tenants")]
  Session --> Exit["Exit check<br/>review of a deliverable,<br/>awb gate at the push"]
  Exit --> Out["Deliverables<br/>public repositories"]
  KB --> Dataset["Public dataset and MCP server<br/>TCP Facts"]
  Web["Console behind a sign-in<br/>projects, facts, prices,<br/>letters and reports"] --> KB
  Web --> Out
  Queue["Build queue<br/>a task or a branch in a sandbox,<br/>the whole suite, then main"] --> Repo["This repository"]
```

- **Entry check.** Customer material enters a project only through one door (`awb import`). Registered names
  become codes, other names become tokens (`[person 1]`: one person keeps one number in every letter case, with a
  German genitive s and as a speaker label, two persons who only share a first name get two), the owner's own name
  becomes the one token `[owner]`,
  secrets are taken out. The register of names lives in an
  encrypted vault that a session cannot read; a session only gets a yes or no from it. Word lists keep ordinary
  words from being taken for names: the lists in `rules/` and, on a host that builds it, a local German list from
  the hunspell dictionary (`sudo awb rules build-de-words`, with `hunspell-ru` installed also a Russian one), which is
  GPL and so never enters this repository.
  A speech recognition writes names in lower case, and the wipe reads them there too: a first name or a common
  surname that is no word, a full name, a name after a title, a name glued to a machine word and a company before
  a company word or a legal form. In running speech it also reads a name from the words around it: a first name
  inside a sentence, a colleague or a contact no list knows, a company before IT, a hotel, a mail address said in
  words, a speaker who says his name (ich bin, my name is), a surname after its cue (my last name is, mein Nachname
  ist, Nachname, моя фамилия), a company after its cue (I work at, I work for, I am with, ich arbeite bei), a first
  name it heard as an ordinary English word where the same word speaks to a person three times or more (thanks, X;
  hi X; X, can you; ..., X?) and nowhere else, the words it made of a surname after Herr or Frau (Frau x y) and the
  rest of a name it cut off after a comma. It reads the speaker in the forms a tool writes it ([Name], <name>,
  (name, 00:09), Name -, Speaker 2 (Name):, the speaker field of a JSON export), a surname with a hyphen, with a
  possessive or of four letters where only a person stands, a name in lower case in a text with capitals after an
  article or a preposition, and a German name in a Russian talk, in Cyrillic or with a Russian ending. The wipe
  learns from every import (`awb wipe-learn`): a harmless word it took for a name is learned once the
  calibration pack shows it opens no leak, a word that could be a name waits for a review, and the learned words
  stay in the vault, never in this repository. The owner reviews the waiting words on the owner console: he marks
  the real names, one button learns the rest through the pack in one run.
  A second model reads the anonymised copies each night (`awb anon crosscheck`, [docs/pii-crosscheck.md](docs/pii-crosscheck.md)):
  what still looks like personal data is logged as kind and file:line, never the value. On the owner console the
  owner sees each finding in its line, ticks the live customer data and one button confirms those (a confirmed name
  becomes a register form) and refuses the rest, whose words the cross-check never flags again. [docs/residual-risk.md](docs/residual-risk.md)
  is the note for customers on what remains.
  The owner's own console screenshots (PNG, JPEG or WEBP) go into `in/` or `emails/` like any file: the intake holds
  each one as a picture on the vault side, like every picture of a document. He looks at them on the owner console
  (Projects, Pictures) and one button releases the ticked ones into `input/FILEID-img/` of the project;
  `awb images release CUST FILEID... --all` does it on the terminal. A page that shows only such pictures is put without `--internal-image`.
- **Work user.** Every piece of work has its own folder with its goal, its rules and its git history. Seven hooks
  watch every prompt, every write, every file or shell call, the start and the end of a session and the compaction.
  A tool guard keeps a session inside its project and an egress filter refuses every host outside a short list.
  The guard also takes every connector tool: a session may use the app's own task list and Claude in Chrome only, in
  the one browser the owner names (`browser_device` in `/etc/awb/paths.conf`, a separate Chrome profile without his
  sign-ins). It refuses the
  tools that run code on a page or upload a file, the consoles, sign-in, mail and account pages of
  `rules/browser-deny-hosts.txt`, and every web address or typed text that carries a name, a code, a secret or a
  home path. It reads a web address the way Chrome does (backslashes, encoded hosts, number forms of an IPv4
  address), refuses intranet and laptop-local names, screens every field of a tool and joins the texts a session
  types, so a code split over two inputs is read whole. A session may not add a connector (`.mcp.json`,
  `claude mcp`).
  Inside a project the checks read no content: the checks stay at the entry and at the exit.
- **Key service.** The keys of the test tenants stay in the memory of a separate service. A session sends a call
  and gets it signed; it never holds a key. A customer bucket whose own name carries a registered name is registered
  once by the owner (`awb register bucket`) and written everywhere as a token such as `<bucket:CUST-XXXX:backup>`:
  the service fills the real name into a call of that customer's project and writes the token in its answers.
- **Exit check.** A deliverable is reviewed (claims, evidence, house style) before it leaves. `awb write out` is the last
  step of a text: check, Russian reading copy and both files in one folder; it sends nothing. The commit gate
  (`awb gate`) refuses registered names, secrets, home paths and a local blocklist at the push of a public repository.
  The name and data check (`awb check`) works in tiers, as other scanners do: registered names, the blocklist and
  secrets block everywhere; a pattern without a register behind it (a URL, an IP address and the like) only warns in
  the internal files of a project (notes, evidence, reviews, calc, terraform, STATE.md, OPEN.md, RESOURCES.md) and
  blocks in deliverables and in what leaves. A false warning or finding gets a fingerprint with a reason
  (`awb check ignore`), never its value; a picture is read by its metadata, never by its pixels.
- **Build queue.** The Workbench builds itself: a task or a finished branch is tested as a separate build user in a sandbox,
  the whole test suite runs on its commit and only a green commit reaches `main`.
- **Console.** The web side behind a sign-in. A reader sees the board, the facts, live prices, the availability of a
  service, the usage and the reports that were put there for him; a login can be limited to some projects. The owner
  has a console of his own on a second host name with a second factor: decisions, imports, tenants, builds and every
  finished letter and report, to read and to copy ([docs/console.md](docs/console.md)).
- **Public dataset.** The checked facts leave about every week as the open dataset
  [TCP Facts](https://github.com/shimoza/tcp-facts) (CC BY 4.0). It is first of all the TCP Facts MCP server (one
  click in Claude Desktop, one line with `uvx` in Claude Code and any other MCP client, read-only, no key; eleven tools,
  four prompts, the topics as resources, a changelog of the facts, other names such as S3 for OBS and the facts
  that conflict, such as the documentation against a live test, shown as a pair with the live fact first) and also
  a Markdown file for any assistant and JSON lines.

On the full setup two system users on one host hold the two sides apart. The person who runs the host (the owner in
the docs) keeps the register, the tenant keys and the originals; a separate work user runs every session. The
quick start below needs none of that. The full picture is in [docs/design.md](docs/design.md).

## What this proves

Each number can be checked with the command next to it, in a clone of this repository or of the dataset.
[STATS.json](STATS.json) holds the numbers of this repository, each with `counted_by`, the command that counts it
again: `python3 tools/stats.py` writes it (`--pytest` counts the tests by collection). The dataset carries the same
kind of file, STATS.json beside its facts.jsonl.

| what | number | check |
|---|---|---|
| tests, each with its status | 7,683, none failing | `jq '.total_tests' build/tests.json` and `jq '[.tests[] \| select(.status != "passing")] \| length' build/tests.json` |
| commits on `main` | 1,610 on 2026-12-25 | `gh api --paginate 'repos/shimoza/tcp-awb/commits?per_page=100' --jq length \| jq -s add` |
| facts in the public dataset, each with its source and check date | on the first screen of each weekly release | `jq -s 'map(select(.id)) \| length' facts.jsonl` in a clone of shimoza/tcp-facts |
| facts tested live on a TCP tenant | on the same first screen | `jq -s 'map(select(.grade == "live")) \| length' facts.jsonl` |
| lab recipes, one live check on a test tenant each | 13 | `jq -n '[inputs] \| length' recipes/*.json` |
| services of the service description, each offered or not | 79 (revision of 18.11.2026) | `awb service list \| head -1` |
| hooks a session runs | 7 | `jq '[.hooks[][].hooks[]] \| length' plugin/hooks/hooks.json` |
| releases of the dataset | one every Monday, and one in between when something important changed | `gh release list --repo shimoza/tcp-facts --limit 1000 --json tagName --jq length` |

The rest of the numbers of STATS.json of 2026-12-25, with the command that recomputes each (`jq -r 'to_entries[] | select(.value | type == "object") | "\(.key): \(.value.counted_by)"' STATS.json` lists them all):

- lines of Python in `awb/`, 195,117: `git ls-files -z -- 'awb/*.py' | xargs -0 cat | wc -l`
- modules in `awb/`, 303: `git ls-files -- 'awb/*.py' | grep -v '/__init__.py$' | wc -l`
- test functions, 9,780: `git grep -hE '^[[:space:]]*(async[[:space:]]+)?def test_' -- 'tests/*.py' | wc -l`; `python3 tools/stats.py --pytest` counts by collection
- commands in the reference, 409: ``sed -n '/^## Reference of every command and option/,$p' COMMANDS.md | grep -c '^### `awb '``
- skills of the plugin, 7: `git ls-files -- 'plugin/skills/*/SKILL.md' | wc -l`
- agents of the plugin, 2: `git ls-files -- 'plugin/agents/*.md' | wc -l`
- commits since 2026-09-28, 1,610: `git rev-list --count --since=2026-09-28T00:00:00Z HEAD`
- build tasks done and branch checks passed and refused: `awb build list`, on the owner's host only, so not in the file of a clone

## Built with Claude Code

The code of the Workbench is written by AI coding agents: Claude Code, and Codex for the web interface until
2026-11-19. They work under the design, review and acceptance of the author.

The author does these himself: the architecture, the rules the agents follow, the red teams of his own designs, the
acceptance tests and every merge decision. An agent never merges its own work.

A change is judged by the build queue ([docs/build-queue.md](docs/build-queue.md)). Its checks run without a model:
the tests, the commit gate, the list of paths the task may touch and a check that no test was edited, skipped or
hollowed out to make it pass. A test replaced on purpose is named, in the task's `tests_replaced` or with `awb build
check REF --tests-replaced TEST` for a branch from outside. A change that fails one of them goes back.

A commit carries the author as the person responsible for it, whoever or whatever wrote the lines. A commit message
may name the agent or the review a change came from.

## Quick start

No sealed host, no vault, no key service and no model needed. Python 3.12 or later and `git`; `gh` to fetch the facts.

```bash
git clone https://github.com/shimoza/tcp-awb.git && cd tcp-awb
python3 -m venv .venv && .venv/bin/pip install -e .
. .venv/bin/activate

gh repo clone shimoza/tcp-facts -- --depth 1    # the public facts
awb kb import tcp-facts/facts.jsonl             # a knowledge base in ~/tcp-kb, every fact checked as it goes in

awb kb find object storage lifecycle            # the first 20 matching facts, each with its grade and check date
awb calc "3 * 0.0218 * 730" --dry               # exact decimals: 47.742
awb service check "Object Storage Service"      # offered or not, with the section of the service description
```

To run the tests as well: `.venv/bin/pip install -e '.[test]' && .venv/bin/pytest`. The tests use invented names
only and a throw-away Workbench each. The laptop edition, the anonymization on a laptop and the plugin for Claude Code
are in [docs/install.md](docs/install.md); the sealed host is in [INSTALL.md](INSTALL.md).

## A few commands

One line each; the docs page next to it has the details and [COMMANDS.md](COMMANDS.md) has every option.

| command | what it does | more |
|---|---|---|
| `awb start project --goal "..." --customer new` | a new piece of work in one command: code, forms, folder and import | [owner guide](docs/owner-guide.md) |
| `awb import CODE --trusted DIR` | customer material into a project through the entry check; with --trusted the fast path: registered forms, blocklist words, secrets (a reference such as `${VAR}`, `var.x` or an IAM action name stays), mail addresses, phones and home paths wiped, no name guessed except the person rules on the comments of code, the report says `trusted fast path: no names guessed`; a text that comes back from a put of the project (a review round) gets only the owner's changed lines checked, the rest stays as the project wrote it, no head added | [customer data](docs/dmz.md) |
| `awb import CODE package.zip` | a source package (ZIP or tar.gz of a repository): every text file a wiped copy of its own with the folder tree kept, `.git` and other tool folders skipped, binaries listed, progress on the terminal, 1500 members in about five minutes; the project gets it as `input/<file id>/`; the private report counts the names left in the data literals of a code copy up to 100000 characters and says `not counted` above | [customer data](docs/dmz.md) |
| `awb import dry-report [CODE]` | whether an intake fix holds on the real originals: the dry run of the failed imports after a deploy that changed the intake, read before the owner runs a redo; each file shows the names wiped in its headings (`heading N`) | [install](docs/install.md) |
| `awb price find ecs --grep s3.large` | live prices with every term | [architect guide](docs/architect-guide.md) |
| `awb price pool ecs --flavor F --os Windows --hours 2720 --term R24` | Reserved for many machines; a workbook line with `mode: pool` does the same | [architect guide](docs/architect-guide.md) |
| `awb pricebook build estimate.txt --lang de` | a price workbook (.xlsx) from a specification, priced live; `awb pricebook diff OLD NEW` compares versions | [architect guide](docs/architect-guide.md) |
| `awb lab run ecs-boot-ssh --project CODE --tenant NAME` | a live check on a test tenant: raise, check, evidence, always torn down | [tenants](docs/tenants.md) |
| `awb lab migrate-veeam plan\|check\|run` | one VM from a Veeam backup into a customer tenant: the steps, the read-only check of the isolated network, the whole run that keeps the target | [tenants](docs/tenants.md), [first run](docs/migrate-veeam-first-run.md) |
| `awb lab run terraform init\|plan\|apply\|destroy\|output\|record DIR`, `state-rm DIR ADDRESS`, `import DIR ADDRESS ID` | Terraform in an open lab run: a security token of the run's tenant (at most 1 h, with only the rights of the folder's types and never users or keys) to the Terraform process only, a plan without the `awb-project` and `awb-expiry` tags is never applied, the end destroys what the state holds and proves it gone (`record` reports a state again without a credential; `state-rm` takes a resource the run recorded out of the state and the end still deletes it; a plan may import a group, an identity provider, an enterprise project, a VPC, a subnet, a security group or rule or an OBS bucket the run made and update it in place; a plan leaves its masked JSON in DIR/.awb-plan.json; `apply DIR -- -refresh-only` changes the state alone; a type the end cannot delete is kept and listed for the owner; a KMS key pending deletion, a disabled enterprise project and a WORM bucket are kept by the owner's word); on a sealed host it runs as its own uid `awb-tf`, which alone reaches the eu-de API | [tenants](docs/tenants.md) |
| `awb lab run progress STEP OF [--next MINUTES]` | where the open lab run stands ("step 3 of 7, next check 14:20 MEZ") for `awb owner status`, the console and the project page, and one mail with the verdict when the run ends | [tenants](docs/tenants.md) |
| `awb lab run start --listed NAME --owner-word TEXT` | a lab run that may list, empty and delete one old resource RESOURCES.md lists without the project code, on the owner's words | [tenants](docs/tenants.md) |
| `awb cloud wait ... --ready N --cluster ID`, `awb lab console NAME --until TEXT`, `awb side wait NAME` | wait for pods inside a cluster of a lab run, for a line on a server's console or for the end of a side session instead of a sleep loop | [commands](COMMANDS.md) |
| `awb lab winpass SERVER --key FILE` | the Administrator password of a Windows server of a lab run into the owner's password store, never printed; the answer is the entry | [tenants](docs/tenants.md) |
| `awb tenant kit ALIAS BUCKET` | owner side: the kit bucket of a customer tenant, reached with `awb lab obs put\|get --kit` without a run | [tenants](docs/tenants.md) |
| `awb deliverable list\|set NAME VERSION\|bump NAME` | the fixed name and the version MAJOR.MINOR of each deliverable of a project, in its DELIVERABLES.md: the file is NAME-VERSION.EXT and the document's version line carries the same version; `awb xchg put` replaces the object of a registered name and refuses a changed file until the version is raised | [bucket layout](docs/bucket-layout.md) |
| `awb review init`, `claims`, `l0`, `pass` | the review of a deliverable before it leaves | [architect guide](docs/architect-guide.md) |
| `awb side start NAME --brief FILE` | side work (a report, research) in a headless session of its own; the worktree gets the uncommitted `input/` files and the local Terraform states, `awb side take NAME` brings a changed state back and never over a main state that changed meanwhile; `awb side open NAME` prints how the owner talks to an ended one himself | [architect guide](docs/architect-guide.md) |
| `awb budget show`, `awb budget model CLASS`, `awb budget sync` | the model budget: which pot pays (the subscription windows, the API credit grants with their expiry), the build runner on the key while the credit would lapse unused, the model per task class (Sonnet for mechanical work, Opus as the floor, Fable only for judgment work) and the shared budget file with the owner's home harness; a daily reading of the Console (grants, purchased, the organisation monthly limit) and of the claude.ai account (usage credits, free Fable resets, the cloud session credit) with warnings before a grant lapses unused or the limit nears; the owner console shows it under Budget | [commands](COMMANDS.md) |
| `awb kb bench run --model M [--class C]`, `awb kb bench compare A B` | a prompt does not survive a model change by itself: before a task class moves to another model, 30 typical questions with known answers (`eval/kb-bench/`) are asked of it, each answer scored right, partial or wrong with a reason, inside a cap on calls and cost. `awb budget` prints a reminder when a class changed to a model without a run of the last 7 days | [commands](COMMANDS.md) |
| `awb kb recheck-run --dry-run`, `awb kb dispute KB-XXXX --source ...`, `awb kb stats` | facts are rechecked by change, not by time: only prices, availability, stock, flavor lists and quotas keep a timer, every other fact holds until its source changed, its last check refuted or amended it, it was never checked live or a project disputed it; the dry run says why each fact is queued, the statistics show error rates, wasted rechecks and weekly growth, also on the page `/facts` of the owner console | [commands](COMMANDS.md) |
| `awb kb reclass --why TEXT KB-XXXX CLASS`, `awb kb retag --add TAG --remove TAG KB-XXXX`, `awb kb recheck KB-XXXX --proved TEXT` | a fact that ages gets a timer and a recheck says what it read: `awb kb add` and `awb kb amend` warn when a fact without an expiry names a version number, a bug, a workaround or a timing and print the reclass line; a recheck of a statement whose own date is over 30 days old is refused until `--proved` names what the new check read | [commands](COMMANDS.md) |
| `awb kb demand` | how often each TCP service is needed, by week, from the ledger, the lab runs and the disputes; hot services are rechecked first and a costly service nobody asks about (MRS, DLI) waits for a question | [service demand](docs/service-demand.md) |
| `awb kb questions` | what customers and partners ask in the projects, by question type and service, from the inquiry entries of the ledger (`awb ledger add --kind inquiry --qtype`): the share the facts answered, the gaps, the new tasks that found fewer than 2 facts and the candidates for the TCP Facts MCP server | [inquiry capture](docs/inquiry-capture.md) |
| `awb dataset build` | the dataset TCP Facts from the knowledge base | [dataset](docs/dataset.md) |
| `awb mcp serve` | the internal read-only MCP server, never public: what runs on the test tenants, billed cost per tenant, project and resource, billed against the price list, the projects and the board, for Claude Desktop and Claude Code without a shell. On the host: `claude mcp add awb -- awb mcp serve` | [tenants](docs/tenants.md) |
| `awb ledger request --done "..." --start-words "..."` | "Запиши в отчет" in a project session: the side task just finished becomes its own request item with start and end in German time, never counted as that project's work (`awb report --period` lists it in the block Requests, the weekly career feed takes it, the console shows it under Requests) | [architect guide](docs/architect-guide.md) |
| `awb ledger drop --date D --match "..."`, `awb ledger rename ... --done "..."` | the report holds blocks of work: remove up to 5 small entries of a day or give one a new text, the old lines kept whole in `ledger/dropped/`; `awb report --period` and `--by project` fold the smaller steps of a project and day into one line "N smaller steps" unless `--steps` | [commands](COMMANDS.md) |
| `awb docs report find`, `draft KB-XXXX --spec FILE`, `list`, `set`, `rework`, `rewrite`, `history` | a proven error of the official TCP documentation as the draft of an issue: only from a fact proven live whose quote still stands on the page, screened for names, codes, tenants and ids; every draft states its category, document type and section and takes the issue form that fits. The owner reviews them on the page Documentation reports of the owner console: he edits in place, changes the category, sends a draft back with a comment for the model, approves or drops it; every version and every action is kept with a diff between versions. A post needs his Publish and a second confirmation |
| `awb career feed` | the weekly evidence file for a CV: one record per piece of work, each number with the command that counts it, codes and names never in it | [commands](COMMANDS.md) |
| `awb context profile [--kind project\|side\|runner]` | what a session loads at its start, by source, in bytes and estimated tokens | [context profile](docs/context-profile.md) |
| `awb context lean [status\|week\|on\|off]` | lean mode for a small subscription: sonnet for new sessions, a weekly cap per automatic job, short hook texts; one switch in the host file | [lean mode](docs/lean-mode.md) |
| `sudo awb web requests list\|create ID\|decline ID` | a reader of the portal asks for a project ("Request a project"), never creates one; the owner creates or declines it here or on the owner page | [console](docs/console.md) |
| `awb gate --selftest` | the commit gate checks itself | [customer data](docs/dmz.md) |

## The buckets

Both buckets, the lab bucket `awb-lab-eu-de` and the owner bucket `awb`, have one layout (the owner's word of
2026-12-05): `<YYYY-MM>/<project-code>/` with the results flat in it, `in/` for the owner's originals before the
intake, `emails/` for the correspondence (what the owner asks, mail of customers or partners; the owner's word of
2026-12-11), read through the same intake as `in/` by `awb import` and `awb inbox take`, and `_archive/` for older
versions; files of no project lie in `shared/inbox/` and `shared/images/`. In the
lab bucket what the owner sends or opens (the HTML letter, pdf, docx, xlsx) lies at the top of the folder and the
Markdown, Russian reading copies and evidence in `src/`; an older issue of a name moves to `_archive/` three days
after a newer one was put (2026-12-09). Every intake for a project also puts its sanitised copies into `input/` of
the project's folder of the lab bucket, `input/2026-12-09-call-notes.md` named by the content, so the owner sees
what a file was without his mail (2026-12-09). A name is
lowercase words by meaning joined by hyphens, `-de` or `-ru` for a German or Russian document and, when the
document is issued again, the German time at the end: `migration-plan-de-2026-12-05-1815.md`. A deliverable with a
version is NAME-VERSION.EXT, `lz-guide-de-1.3.pdf`, recorded in DELIVERABLES.md of the project: a put of it replaces
the object of its name and a changed file needs a raised version first (`awb deliverable bump NAME`). Every time is
German time. `tools/bucket_relayout.py` and `tools/bucket_src_archive.py` move the old keys and
`tools/bucket_input_backfill.py` puts the copies of earlier intakes;
[docs/bucket-layout.md](docs/bucket-layout.md) has the details.

## Documentation

- [docs/design.md](docs/design.md): the parts, the folders of this repository and the personal parts
- [docs/dmz.md](docs/dmz.md): customer data at the entry, inside a project and at the exit
- [docs/architect-guide.md](docs/architect-guide.md): what it does for an architect, the main commands, PDF and Word
- [docs/tenants.md](docs/tenants.md): test tenants, the key service, lab runs, the helper key of a customer tenant (its IAM policy and pass entries) and Windows lab machines
- [docs/migrate-veeam-first-run.md](docs/migrate-veeam-first-run.md): the first live run of `awb lab migrate-veeam` on a customer tenant, command by command, with what to watch and the 115-minute limit
- [docs/migrate-vmware.md](docs/migrate-vmware.md): VMware machines from an RVTools export, what stands in their way, the licences, a worked example
- [docs/lab-creates.md](docs/lab-creates.md): what a lab run records and ends, the table of every create with its id field and its delete
- [docs/exchange.md](docs/exchange.md): files in and out of a project
- [docs/bucket-layout.md](docs/bucket-layout.md): the one layout and naming scheme of both buckets and the move into it
- [docs/console.md](docs/console.md): the board, the console and the console how-tos
- [docs/dataset.md](docs/dataset.md): the knowledge as the dataset TCP Facts, its signing and its MCP server
- [docs/install.md](docs/install.md): install, the test suite, the laptop edition and the plugin
- [docs/owner-guide.md](docs/owner-guide.md): the daily work of the owner, requests, frictions and the hand-over
- [docs/operations.md](docs/operations.md): the recovery pack, the deploy, the sealed setup and the alert channels
- [docs/limits.md](docs/limits.md): every guard limit (time, size, count, rate), why it exists and whether it is still right
- [docs/pii-crosscheck.md](docs/pii-crosscheck.md): the nightly cross-check of the anonymisation by a second model, its log, its caps and the way from a miss to a rule
- [docs/residual-risk.md](docs/residual-risk.md): the one-page residual-risk note of the anonymisation for customers (template)
- [docs/build-queue.md](docs/build-queue.md): how the Workbench builds itself
- [docs/context-profile.md](docs/context-profile.md): what a session loads at its start, the cuts and the open proposals
- [docs/lean-mode.md](docs/lean-mode.md): the switch for a small subscription, what it changes and the measured reasons
- [INSTALL.md](INSTALL.md): the sealed host, step by step
- [COMMANDS.md](COMMANDS.md): every command and option, generated from the code
- [INTERFACES.md](INTERFACES.md): the interface of every module
- [recipes/README.md](recipes/README.md): the format of the lab recipes
- [plugin/README.md](plugin/README.md): the Claude Code plugin
- [CHANGELOG.md](CHANGELOG.md): what changed, one entry per week

## License

The Workbench is licensed under the Apache License 2.0. The text is in [LICENSE](LICENSE), the copyright in
[NOTICE](NOTICE). The facts of TCP Facts are CC BY 4.0.
