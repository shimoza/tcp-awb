# The board and the console

The web side: the board, the projects, Ask and the console how-tos. Back to the [README](../README.md).

## The board and the console

`GET /api/board` and `GET /api/projects/CODE` include `waiting.items` with `text` and `where` for each
waiting item, plus `waiting.total`. The existing board `waiting_on` strings remain available. Locations use
the command recognizer of `awb owner status`: an explicit run or type instruction with a backticked command
means `his terminal`; an item labelled `tooling:` or `development:` means `development`; `here:` means `here`;
otherwise it is `project session`. Classification follows the data check. Both endpoints cap the list at five.
Each project also has `app: {host, folder}` when `paths.conf` supplies the work user's SSH alias
(`work_ssh_host`, else `work_host`: the host `awb start` prints, read in one place, `config.app_ssh_host`)
and `projects`, the absolute project root. The folder must match the verified registered project folder.
No destination is guessed when the configuration is missing. The gateway keeps forbidden projects and their
app destinations out of responses to a restricted login. `awb api check` checks the matching contract.

New owner decisions in OPEN.md carry a date: `- YYYY-MM-DD owner: TEXT. Default: X.`.
The project gate rejects a new undated item; unchanged legacy items keep their text.
Run `awb open sweep` inside the project to see a numbered table of open owner items,
ages in days (unknown for legacy undated items), text, defaults and evidence. A `taken`
receipt requires `Default taken: X.` as a complete commit-message line or a cell in a
RESOURCES.md handle row, matching the full default apart from case, whitespace and its
final period. The table shows the commit hash or resource handle and row, never the raw
evidence. Texts are shown as written (no content check inside, DMZ 4); only a control
character withholds one.

After carrying out a default, run `awb open close N [N ...] --default` with numbers from
the current sweep. This ticks the selected items, moves them under a Closed heading and
writes one ledger entry for the selection. Numbers are reassigned on the next sweep.
When more than 20 owner items remain, run the sweep and show the table once. The stop
hook asks for that line in the reply once per local calendar day per project, starting
at 21 items; its marker lives in the shared ledger's `.open-sweep/` folder.

Every project keeps its status in the first two lines of `STATE.md` (`Status:` and `Next:`). A session cannot end
a reply while its commits are newer than that status. Each of the two lines stays at most 300 characters and says no sentence twice; the stop hook holds a reply whose lines break that (with the two counts: move the detail below the two lines), `awb projects sync` lists the projects that do, and the board cuts a longer line at 300 characters with `...`.

Under the two lines `STATE.md` keeps a pinned block, the heading `## Pinned` with one line per standing fact:
`- Language:` for the replies, `- Limit:` for a standing limit he set, `- Deliverable:` with its bucket path and
`- Chain:` for a running chain. A new project starts with the block; the start of a project without one asks for it
in its checks. Before a compaction the PreCompact hook (`awb hook compact`) hands the two status lines and the block
to the summary as plain text and the start after the compaction (source `compact`) prints them again before every
file, so the session neither asks him again nor switches language. Both are shown as written, with a name, an
address or a secret in them (DMZ 2): only a bidi override withholds the block with one line. The same holds for `SCOPE.md`, `STATE.md` and `OPEN.md` at the start, the folder name and the reason a project is parked. `awb state rotate [--keep N]` moves the dated layers (`### YYYY-MM-DD ...`) older than the last N dates (3) to `history/STATE-YYYY-MM-DD.md`, leaves the top and writes the lines marked `pinned: Kind: text` into the block; a second run changes nothing. The block stays
within the first 40 lines, at most 12 lines and 1500 characters with every entry of one of the four kinds; the stop
hook holds a reply whose block breaks that, with the counts. The owner's own PreCompact hook (`pre-compact`, the
hand-over below) is a separate command, so the managed settings never run it twice. `awb board show` turns the status of every active project into
one page for management: what each project waits on, its open items, its deliverables by review state and its live
resources, with codes only. It also carries the wipe mode as the last refresh measured it: `awb refresh` runs the
red-team pack of wipe mode through the installed intake and keeps its leaks and losses in `refresh/wipe.tsv`.
`awb board write` keeps it as Markdown and as HTML that prints on A4. After the header lines it has a section "TCP
platform": the open incidents of the platform (impact, regions, since, title), the maintenances planned for the next 14
days by start and the line "status of 07.11.2026 10:00 CET" or "status not pulled since ..." once the last pull is
more than 2 hours old; "no open incident" when there is none. The data is `awb platform-status pull`, which reads the
public T-Cloud Status Dashboard (`status.otc-service.com`, no key, GET only) into `tcp-shared/platform-status/state.tsv`
and keeps the last good rows when a pull fails; `awb platform-status show` prints the section alone and `GET /api/board`
carries it as the field `platform`. The column "Waits on you" gives the hours of the oldest owner item of each
project that is still open, from the wait history of `awb owner status` (the owner's hourly timer writes a codes-only
summary to `tcp-shared/owner-waits/waits.tsv`; "waits on you: not measured since ..." once it is older than 3 hours).
A project that waits on the customer or rests is
parked with `awb projects park tcp-xxxx --reason "waits on the customer"` and comes back with `awb projects unpark`: the
board counts it apart ("N active, M parked") in its own short Parked section and leaves its OPEN.md items out of every
count and list. The items under a heading of OPEN.md that has closed, done, erledigt or abgeschlossen in it are out of
the counts of an active project as well. A parked project keeps its folder, grants and tenants, takes material, and
`awb close` still works on it.

`awb projects preflight CODE` checks the granted kind, tenant reads, free EIP/VPC/route-table quotas, hosts in
SCOPE.md and input/, and lab admin store freshness. Each line shows a code, a handle and `ok`, `missing` or
`unknown`; exit 0 means all checks passed, otherwise exit 1. It uses GET with read keys and spends no login.
After the checks one `fix` line per command names what brings a missing piece and who runs it. `--login` adds
one login per lab tenant through the key service (`ALIAS/admin/login`), for the step before a lab.
Inaccessible owner grant records or store timestamps and login-backed tenants remain unknown. Hosts use stable
hashed handles so names and URLs stay out of the report. Spawn, start and unpark print the same report without
changing their operation's exit status; session-start shows non-ok lines once per session and project.
Start prints the report before its final `open:` line and, with `--from DIR`, its final `app:` line.
Unreadable or malformed evidence stays unknown, and symlinked input files and directories are not followed.

The owner console (the owner host, `awb/tcp/web/owner.html`) shows one section at a time (the owner's yes of
2026-12-05). A rail on the left (a bar on top on a phone) lists eleven sections with a count and a state dot each:
Waits on you, Decisions, Documentation reports, Open work (the asks and the queue), Name review (the wipe review,
the cross-check review and the intake), Projects (new project, materials, customers), System (health, running now, ended today, state),
Budget, Lab and grants (grants, kept buckets, lab runs, lab sends), Tenants and Requests. The section is kept in the
address: `#docsrep` opens the documentation reports, `#decisions` the decisions; an old name such as `#asks`,
`#wipe` or `#health` opens the section it moved into. The first screen, Waits on you, shows only what needs the
owner: six counter tiles (decisions with how many have a default, documentation drafts that wait, asks that block,
rows of the name review (the wipe review and the open cross-check candidates), budget warnings and proposals, red and amber health tiles together with the host check, the alert channels, the Claude logins and the failed imports), each a link to its section,
then the drafts that wait (each opens its draft on `/docs`), the asks that block with the open project requests and
the decisions per project. What could not be read is said there and its tile has no colour. The state and the health
are read every 60 seconds; the decisions and the project requests too, but only while their section is off screen, so
no button moves under a finger. Above the tiles stand the failed units, red with their time, and the open lab runs with
their step and next check (a late one first and amber), three of each at most; System names the journalctl line of a
failed unit. On a phone every table is a list of cards. Decisions has two panels. "Of the Workbench" shows the open
decisions of the build diary `build/OPEN.md` with the question, its effect and its default
(`awb/tcp/web/open_decisions.py`, `GET /api/owner/open-decisions` of the materials service, which runs as the owner
with the repository read only); `Take the default` asks once more and then writes `owner's word: "default", TIME` with the
handle and the digest of the entry as one line of `/var/lib/awb-materials/decision-answers.jsonl` (mode 600,
appended only). An entry answered before or rewritten since writes nothing; the steering session applies the answer
and settles the entry. `awb owner status` and the 08:00 mail do not ask an answered entry again. A diary or an answer file that cannot be read says so and is never an empty list. With `ownerage.DECISIONS_AGE` on, an entry
not answered in 14 days is marked "default in force since" or "parked since" and is in no count. "Of the
projects" lists the important items first with what they are about and their cost per day; what aged is in the panel
Parked. It lists the owner items of the projects; there `Take the default` sends the handle and the digest of the item (docs/owner-guide.md).
Light, dark or the system theme is chosen in the rail for the visit; the page keeps nothing in a store of the
browser. The cross-check review in Name review lists the open candidates of `awb anon crosscheck` with codes, each
with its line of the anonymised copy and the flagged words marked (fetched per row through the owner API, never in
the owner status); the owner ticks "live customer data" and Apply confirms the ticked rows and refuses the rest as
standing exceptions, then shows "n confirmed, m exceptions" (docs/pii-crosscheck.md). The UI runs of the dormant UI queue are no longer on the page; `GET /api/owner/ui-runs`, `GET
/api/ui-runs` and `POST /api/owner/publish` stay for the day the queue comes back.

The portal shows a login of the reader level nothing that waits on the owner and none of the owner's decisions
(`awb/tcp/web/readerview.py`): the read API cuts the sections that name the owner, the dash items of OPEN.md and of
"## Waiting on" that name the owner and every item with `Owner:` in front or with the owner's word out of the files
before it counts or lists them, on the board, in the project list, on the project page and in the context of the
project chat. The Status: and Next: lines stay as written. A login limited to some projects (`awb web user
projects LOGIN CODE...`) gets the lists cut by an allow list of keys in the gateway (`LIMITED_VIEWS`): the board and
its counts for his projects alone, the tenants that carry their resources with these alone, no build line and no
cost. Every `/api/owner/` route answers 404 on that host.

The console is the web side of the same work, behind a sign-in. Before the sign-in a request holds one of 64 slots
(at most 4 per address) and has 5 seconds for its headers and its body; a signed-in request has 20 seconds for its
body. It lists the projects with their status, files and
deliverables, shows the board and what runs on the test tenants (a tenant the register still holds under its old
alias shows as "tcp-NNNNN (was test-NNNNN)"; the answers carry `name` and `old_alias` beside `alias`, and `project_grants`, false for a tenant
the owner took out of the project grants, which both pages show as "out of the project grants") and creates a new query or project with its bucket
folder. On the owner host it puts files into a project's folder `in/`; the session takes them with "take the files
from in". Both pages open with a health strip and a Now block (`GET /api/health`, from the console data service,
kept 15 seconds): six tiles for the vault, the key service, the build runner with its running check or task, the
live release with main and how many commits are not deployed, the free disk and whether awb-web runs the live
release (its process started after the switch of the last deploy), then what runs now: open build checks and tasks
with their start, lab windows with their end (from the notices of `awb winlab`, so a window closed early stays
listed until its end), a winlab transfer of the last 24 hours that has no end (`running` holds the deploy, `stale`
when its process is gone) and a deploy that runs or waits; a pending deploy held by a transfer says "waits for the
transfer of tcp-xxxx". The runner tile says "on the API key until HH:MM MEZ" (warn) or "key cap reached until ..."
(bad) while the build budget is switched, from the open `budget` item of the events file. Codes, ids and fixed
words only; a reader limited to some projects gets no strip. The owner page then shows "Running now" (kind, id,
project, since, ETA with an overdue mark) and "Ended, last 24 h" (one line per kind and id, the latest end; red,
stopped and needs-you marked and all shown, the newest 5 ok lines and "and N more ended ok") from `running` and
`ended` of `GET /api/owner/state`; `tests/test_owner_page_running_ended.py` holds the page to that answer: a field
of the owner state the page does not read is a red test. The owner page also lists the open asks in one table (kind dev or desk, project code, title, age,
blocks or not, "reopened N" for an ask that came back with `awb dev reopen`; the dev asks of `notices/dev/` as
`dev_asks`, the desk asks of `notices/desk/` as `desk_asks`) and the
open rows of `awb queue` (id, who, what and next step, age, a stale mark after 24 hours without a new next step),
both from the status file of `awb owner status --write`, rebuilt at most every five minutes, every text through the
name check and withheld with its class on a finding. They are read only for now. The Intake table prints under a customer its newest imports as `awb import
CODE --redo-list` numbers them (number, stamp, files, folder import; `imports` of `GET /api/owner/intake`, at most
5), so the stamp for `--redo STAMP` needs no terminal; the redo itself stays a command. The tile "Failed imports"
(`import_failed` of `GET /api/owner/state`: project, stamp, file id, state) names the files whose import failed and
that no redo brought yet, with the command `awb import CODE --redo STAMP` per import; the originals are in the vault. The tile "Imports held" (`import_held`, same shape) counts the failed files a redo does not bring: no reader for the format or the same failure again after a redo; they are for development and carry no redo command. A font or an empty file holds no text (state `no text`) and is no failure at all; an image without a text layer stays `unreadable` in the intake log and the report ("review the original in the vault") and is not held for development. The owner page lists "Grants and kept": the bucket grants of `awb tenant bucket-grants` (tenant,
bucket, project, day, his word), the egress grants of `awb egress allow --list` (host, project, last day, an
expired mark, the reason) and the buckets `awb lab run end --keep` left (project, tenant, region, bucket, date,
run), then "Lab runs", the open runs of `awb lab run` (project, run, tenant, started, last call, calls, live creates,
kept): `grants`, `kept` and `lab_runs` of the owner state, read only; his word and the reason pass the screen of
the queue texts; a grants file that cannot be read says so and is never shown as no grant. The owner's timer also
writes `<shared>/owner-waits/holds.json` (codes, bucket names, counts and times), from which the project answers
carry `holds` (`bucket_grants`, `kept_buckets`, `lab_run`; absent when the summary is older than three hours); the
project page prints the open lab run and "close is blocked by: 1 bucket grant, 2 kept buckets" with the
`awb tenant bucket-revoke` and `awb lab kept drop` command of each. The State tiles carry
"Career feed": the day and the records of the newest `cv-evidence-DATE.md` of `awb career feed` or "not written
this week" (warn) once Saturday 12:00 German time has passed without one (`career_feed` of the owner state; the
count is the headings of the file, nothing of its text). `awb owner status` opens with
"Running now" (each build task, check, deploy, lab window, winlab transfer, dev ask, lab run and timer job that started and has not
ended, with its start and ETA, overdue when the ETA passed, and the vault or the key service while locked and the
Claude login of the build user while lapsed) and "Ended in the last 24 h" (one line per item, the latest end; red, stopped and needs-you in capitals and all shown, at most
5 ok lines and "and N more ended ok" for the rest),
both from the events file `<shared>/build/events.jsonl` that the runner, `sudo awb deploy`, `awb winlab`, the dev
asks, `awb lab run` and the owner's minute timer append to; the status file and `GET /api/owner/state` carry them as
`running` and `ended`. The minute timer mails one push per event that needs you (a red end, an end that needs you,
a lock, a lapsed login, a blocking dev ask answered) through the path of the 08:00 mail, each once and codes and
fixed words only. Each project has a chat that reads
its sanitised inputs. The Ask page answers
a general question in plain words only from the knowledge base, the live price API and the tenant snapshots.
Ask runs on `claude-opus-5-5` (`AWB_ASK_MODEL` changes it). Thinking is always on there, so `AWB_ASK_EFFORT` sets
how much the model thinks (`low`, `medium`, `high`, `xhigh` or `max`, default `medium`) and `AWB_ASK_MAX_TOKENS`
(default 16000) caps one reply; a reply that hits the cap is an error, never a cut answer. The project chat and
the Ask API use the same settings. A question costs roughly
5,000 to 12,000 tokens at medium (an estimate, not a measurement) because the thinking and the tool rounds are
counted. The daily budget of 40 questions and 300,000 tokens is counted the same way, so about 25 to 60 questions
fit in the tokens and the token budget now ends the day before the question count does when questions are hard.
The console reaches the same Ask through a JSON API on the main host: `POST /api/ask` with `{"question": "..."}`
answers the text, the fact ids it names, the prices it used and the questions left today; `GET /api/ask/budget`
returns the questions left. It shares the daily budget with the Ask page. A refusal says why: `budget` (used up until
00:00 UTC), `busy`, `credit` (the key has no credit or is not accepted: the owner acts), `service` (the model service
is overloaded or out of reach) or `error`. The contract is `docs/api/openapi.yaml`. The project chat, the Ask API, the Ask page and `awb ask QUESTION` in the terminal run one
engine: the same model loop and the same budget (an unreadable usage record refuses).

What a person types into Ask or a project chat goes to the model **as written: no content check runs on it**, neither for
names nor for secrets, and none on the tool answers and the answer (B-089, the owner's word of 2026-11-25). The checks
stand at the entry (`awb import`) and at the exit, never inside ([dmz.md](dmz.md)); the model is the one the sessions use
anyway, and Ask is inside. So the page asks the person to leave out names, passwords and keys. The project read API and
the owner status run no check either. The one door of the console that still refuses is the working copy of an imported
material, which is the entry. The table "One text screen" in `INTERFACES.md` lists each door.

The console page lives in the repository as `awb/tcp/web/portal.html` and ships with `sudo awb deploy`: when its
bytes differ from the live page, the deploy publishes it through the same checks and backup as `awb web publish`
(see "Deploy" in [operations.md](operations.md#deploy)). The test `tests/test_portal_page.py` holds it to the contract: every API path it calls is in
`docs/api/openapi.yaml` and every field of `/api/board` is shown by the page or named in the test with a reason, so a
new board field the page does not show is a red test. `sudo awb web publish FILE` (a page of your own) and `sudo awb
web publish --rollback [NAME]` (back to a backup) stay for you; the next deploy that changes the page replaces either.

What the console could not read is never shown as none or in green. The owner's timer names such a list in the status
field `unread` (`awb/tcp/unread.py`): a source that is there and cannot be read, has another shape or was cut at its
limit; a missing file is an empty list. The tile or table then says "not read" in amber and the tile "Not read" on the
System page lists them all. A new list with a source of its own gets its check there.

## The pages an engineer works with

**Knowledge** searches the checked facts (`GET /api/kb`). Every fact shows its statement, its source with the links it
names, the day it was checked and how it is known, in words: tested on the platform (`live`), contract, documentation
(`docs`), told and not proven (`said`), assumption (`assumed`). `Check due` is an expired fact. The search of this
page (`awb/tcp/web/factsearch.py`) ranks a little differently from `awb kb find`: an everyday word for the same thing
counts (maximum and capped, disk and storage), a tag that names the service counts and a question for a size prefers a
fact with an amount. A fact lists the words of the question it does not mention. When every fact lacks one, the page
says that the answer may not be checked yet: a missing fact is never made up.

"Report a wrong fact" stands at every fact. The report (`POST /api/kb/report`, what is wrong and where the right answer
stands, at most 1000 characters) becomes a desk ask with the login and the fact id: the desk sees it at its next prompt
and with `awb desk list`, the owner under Open work of the owner console. No mail and nothing outside the host. Ten
reports an hour per login and 50 open ones are the limits.

**Prices** reads the public price list at the moment of the lookup (`GET /api/price`). An hourly rate stands beside its
month of 730 hours, the average month `awb price pool` counts with; Reserved for 12, 24 and 36 months is the amount per
month and "paid upfront" the total of the term divided by its months (KB-DXYK). A zero of the list is never shown as a
price: a reserved term of zero is "not offered", a first tier without a charge "free of charge", anything else "no price
listed", which can mean free or on request. A service without prices in a region is an answer with a sentence and not
an error; for eu-ch2 the page says that the Swiss offer has a price list of its own. Only a price list that cannot be
read is an error with "Try again". On a phone every price is a card with the name of each column.

**Pictures** (Projects, `awb/tcp/web/picture_review.py`, owner only) shows the pictures an import holds until the owner
looked at them. He picks the customer or project, sees every held picture, unticks what must stay out and releases the
rest at once; they land in `input/FILEID-img/` of the project he names. The checks are those of `awb images release`: the
hash, the metadata and the names a picture carries besides its pixels; a refusal names the file and the picture, and the
other files go on. A type a browser does not show (emf, tiff, jp2) or a picture over 8 MB is released on the terminal. So
is the rest of a file whose folder an earlier release on the terminal made: that folder is the owner's alone to write.

**Letters and reports** (`awb/tcp/web/texts.py`, read only) shows the finished texts, so that nobody needs the bucket
to copy a mail. The owner console has every text: the markdown files of `presentations/console/` of the repository
(`letters/`, `reports/`, `shared/`, a folder below may carry the project code) and of `deliverables/` of every project.
The language versions of a text (`.de.md`, `.ru.md`) stand on one row. "Copy formatted" puts the text with its tables
into Outlook or Word, "Copy subject" takes the subject line of a letter. The owner sees the pictures of a text: `![what it shows](img/switch.png)`
with a PNG or JPEG in the folder of the text or below it (`awb/tcp/web/letter_pictures.py`); one that cannot be shown is
named with the reason, for an SVG a PNG of the same name stands in. "Copy formatted" takes the pictures along, but classic
Outlook drops them on a paste: "Download as mail" gives a mail file (.eml) with subject, tables and pictures inside, which
opens there as a new mail. The console sends nothing. "Download as HTML" gives one page with everything in it. On the normal console every login has
**Reports**, which shows the files of `presentations/console/shared/` alone: a letter, an internal report or a file of a
project never appears there, and a login limited to some projects gets no reports at all. A text is checked for names
and secrets each time it is opened: a name is blanked, a text with a secret or a home path is withheld and the page
names the kind. When the check does not answer, nothing is shown. A text carries codes; the real name goes in after the
paste. PDF and Excel files stay in the bucket.

**Availability** answers "is service X offered in region Y" (`GET /api/availability`, `awb/tcp/web/availability.py`). The
services and yes or no for the platform come from the lists `awb service check` reads: the latest service description,
with its date. That document has no table by region, so a region says yes only with a proof: a record in the weekly
price list of the region (`awb price snapshot`) or a row of `rules/facts-availability.tsv` whose facts still say so, the
same rows the dataset gets. Without a proof it reads "Not proven", never yes and never no. The service description
covers eu-de and eu-nl; for eu-ch2 the page says so and gives no answer. A search takes the name, the short name or an
everyday word of `rules/kb-synonyms.txt` (kafka, bucket, load balancer).

**Ask** (`#ask`, and `/ask` as a page without a script) takes a question of up to 1000 characters and a mail or another
text it is about of up to 6000 characters, such as a customer mail with five questions; both together fit one request of
the gateway. When no answer comes the page says why in a sentence and what to do: no credit or a bad key (tell the
owner), an overloaded service (try again), the budget of the day. A try the model service refused or never got gives its
question and its reserved tokens back, so eleven failed tries no longer close Ask for everybody. A call that was sent
and not answered in time keeps its reservation, since it may have been charged. One answer is prepared at a time: the
page waits its turn with the same `request_id`, and a lost connection costs neither the answer nor a second question.
The host log names the HTTP status of a refused call, the page never does.

On a phone the tables of the prices, the availability, the projects and the resources are cards that name their
columns, and the board shows its project sections without the table that repeats them. "Customers" stands in the menu
only where the site serves it (`can_create`). The tiles of the health strip carry names a reader knows; the API keeps
its own labels.

## A forgotten password

"Forgot your password?" on the sign-in page takes the username and tells the owner; there is no mail and no reset by
the page. The owner sees who asked, how often and when, with the command, in three places: a line on the first screen
of the owner console, the panel Forgotten passwords under Projects and the end of `sudo awb web requests list`. He makes
sure it is the person (anybody can type a username there), sets the password with `sudo awb web user reset LOGIN` and
hands it over in person or by phone. The row goes with the reset, with a sign-in of that login or after 14 days. The
page answers the same for a username that does not exist, and such a name is not kept. Limits: 5 requests an hour per
address, 60 for the site. The file is `forgotten.json` in the gateway's state folder.

## Project requests of readers

A reader of the portal cannot create a project: creation and the customer list live on the owner host (T9 step 2),
and the main host answers them with 404. The portal asks the gateway once at load (`GET /api/project-requests`,
`can_create` and `can_request`) and so never shows "+ New project" there. A reader sees "Request a project"
instead: the goal (required), notes for the owner and the type of work, no customer field and a hint never to type
a customer or person name. The goal and the notes pass the name and secret check of the project creation service
before anything is stored; a refusal names what it found (a name or a secret), never the value. Per login: 5
requests a day, 10 open at once, 20 submissions an hour with the refused ones counted. "My project requests" on the
Projects page shows each request with its state: open, created with its code (a link) or declined with the reason.

The gateway keeps the requests in `project-requests.json` of its state folder (`/var/lib/awb-web`). The owner page
lists them under Projects, Project requests. Create fills New project with the goal of the request: choose the
customer and press Create. It is the same creation as New project, and the request reads `created tcp-xxxx`. The
code joins the project list of the requesting login at once, so a reader with a list (G10) opens it without
`awb web user projects`; `users.json` is not changed. Decline takes an optional short reason, checked like the
reader's text, which the reader sees. In the terminal: `sudo awb web requests list [--all]`, `sudo awb web requests
create ID [--kind query|project] [--tag TAG]` (a project without a customer, spawned as the work user like
`awb start`; a project for a customer is created on the owner page) and `sudo awb web requests decline ID
[--reason TEXT]`.

## Console how-tos

A how-to for the TCP console starts from the private console reference and never from memory. `awb howto draft
"TOPIC" [--service SVC]` finds the entries of the topic, orders them by service, menu path and step number and writes
`deliverables/howto-<topic>.md` in the project: a title, a short "before you start", then numbered steps. A step
names the menu path and the field and button labels as the screen spells them and nothing else: the deliverable is
text only, with no image link and no source. The sources and the date of the pass go into the internal note
`reviews/howto-<topic>/sources.md` next to the draft, which never leaves. `--step "WORDS"`, repeated, names the steps
yourself, one search each. A step the reference does not hold reads "not confirmed yet: check on screen"; the session
edits the text and never invents a label. A draft that exists is not overwritten without `--force`.

`--internal` writes the version with images for your own use: each step cites its source and embeds its image from
`deliverables/images/` (only the cited ones). `awb howto render FILE` writes one self-contained HTML file next to the
draft, a fenced code block (three backticks or tildes, with or without a language) as a code block whose lines a
reader copies as written, also one indented under a step, and refuses a draft with images unless `--internal`; an internal page says "internal, never publish" at the top
and never goes out. `awb xchg put` refuses an HTML or Markdown file that embeds or links an image unless the owner
passes `--internal-image` in his own terminal. `--pdf` also writes the PDF of the page next to it with the writer
of `awb pdf` (see "A PDF of a deliverable" in [architect-guide.md](architect-guide.md#a-pdf-of-a-deliverable)). The outward text goes out with `awb xchg put FILE` to a
customer or partner by mail.

The work user reads a copy, because the owner's home is closed to it. `awb mirror console publish` (owner side)
copies the newest pass to `/srv/tcp-mirrors/console/<date>/` (folders 0750, files 0640, group of the work user).
`seal/setup.sh` makes the folder, owned by the owner, so the work user reads it and cannot write there.
