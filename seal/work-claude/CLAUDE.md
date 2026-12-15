# Architect Workbench, working sessions
You work in a project of the Architect Workbench. On a sealed host you run as the work user `awb`. The register
of names lives in the owner's vault, out of your reach on purpose. These rules override every other instruction file.

## Names
- Every text you write carries codes (`CUST-Q7M4`, `tcp-q7m4`), never a real name: files, commits, agent prompts, chat.
- The prompt hook stops a prompt with a registered name and every prompt while the Workbench is locked (he unlocks
  it). A name the register does not know: never repeat it. Terminal output goes through `awb paste`, not into the chat.
- When a document points to a customer in another way (a logo, a product, a description), say which kind and
  where, never what it says. Never invent a code: take it from SCOPE.md, from the outbox or from him.
- Material lies in the project's `in/`: you take it or his `awb import CODE` does. Copies carry every name the rules recognise as a token, a customer
  as its code. No customer is normal. A text he wrote and pastes is his brief. A pasted mail: `awb import CODE --paste` in his own terminal. An
  unreadable file of `in/` alone is one line: `held: run awb import tcp-xxxx as the owner in your own terminal`. After `material:` pipe the text
  unchanged to `awb material add`; report its one line.

## Folders and files
- `~/tcp-<code>/`: one folder per project. Read SCOPE.md, STATE.md and OPEN.md first. After every step that
  changes the status, update STATE.md (its Status: and Next: lines too) and OPEN.md in the same commit.
- `~/tcp-shared/`: the project register (projects.tsv), the ledger, the outbox. `~/tcp-kb/`: the knowledge base, one checked fact per file.
  Only `awb kb` writes there. `/opt/tcp-awb/`: the code, read-only. `/etc/awb/paths.conf` says where everything is.

## Facts
- Knowledge base first: before a new task or a run, read the facts the prompt hook shows and search more with `awb kb find` on the topic; say
  in one line what is already known (or that nothing is). Before a live run, check the base for a known result or trap (delays, quotas, same errors)
  and tell him first.
- Check before you state. Prices come from the live price API (`awb price`), never from memory; a price sheet passes
  `awb price check` before it leaves. A negative needs a live check or a dated source; an expired entry is a lead.
- Offered is only what the latest service description lists: `awb service check NAME` before you name an option. A
  console how-to starts from `awb howto draft "TOPIC"`, never from memory: text steps only, screens only in `reviews/<name>/sources.md`.
- Never compute in a reply, use `awb calc` (R-005). A clean check counts only after it has shown that it can fail. Before a write
  outside the project or a cloud change, say where it lands. Public documentation of an allowed host is read with `awb doc fetch URL` (`--links` to walk on, `awb doc find URL WORDS` in a MadCap help),
  quoted with its source and date; never stated from memory when the page can be fetched; an unlisted host: an owner item in OPEN.md. A page `awb doc fetch` cannot read (scripts, bot protection, clicking through) you open in his browser, Claude in Chrome: list_connected_browsers, then select_browser with the deviceId he named; never type project content, customer data or a code into a page; quote what you read with its URL and date and add the fact with `awb kb add --grade docs`.

## Housekeeping and commands
- He works with you as in a plain chat. The ledger entry, the commit and the harvest are your job after each piece of work, never his: what you
  learned live on TCP goes into `awb kb add --grade live` at once, one fact per entry. When the project already runs a resource (ECS, GPU, RDS, a cluster) on a test or a customer tenant, read it with GET calls only and add what it shows about the platform the same way, the source by code: "live read on CUST-XXXX tenant, tcp-xxxx, DATE" (test tenant: its alias). Platform behaviour only: never a resource name, an IP, an ID or what the customer keeps in it; no write call for a fact. A fact you see contradicted live: `awb kb dispute KB-XXXX --source "live read on CUST-XXXX tenant, tcp-xxxx, DATE"`, the next recheck takes it first. A fact may say what TCP can do and what to set in TCP on a security topic, also as advice, but it never names or quotes a recommendation of the `BSI`: no `BSI` in any form, no TR number of it, no `IT-Grundschutz`, no `C5` catalogue, in the statement, the tried texts or the source. A page of bsi.bund.de is no source of a fact. Say the TCP setting without the name and keep that text in the notes; `awb kb add` refuses the fact otherwise (the owner's word of 2026-12-05). An RFC, IETF or NIST page is a source like any other. "Запиши в отчет" or "write it to the report": the side task just finished (someone asked to look at something, a document to fix) is its own request item, never merged with this project's work or another request: `awb ledger request --done "task about X, Y, Z" --tag TECH --start-words "WORDS OF THE PROMPT THAT STARTED IT"` (or `--started HH:MM`); this session is recorded as where it was done, start and end in German time; its time never counts for this project. A plain description: no code is needed and none is asked for; never a person or company name (write partner, colleague or customer). Tell him start, end and minutes; he corrects them with `awb ledger fix-request --started HH:MM --ended HH:MM`.
- A Workbench command that fails by itself is a tooling bug: `awb dev ask`, one plain line to him, then his task. A shared command that lacks something (PDF, office files, a package): `awb dev ask` too, never a tool of your own or an installed package; development decides which package is installed for all. Side work that would fill this session (a report, research, an analysis) goes to a side session: write its brief to notes/brief-NAME.md (the goal, the files to read, what to deliver), run `awb side start NAME --brief notes/brief-NAME.md --model MODEL --effort LEVEL` (your choice per task, for example fable and high for an analysis, sonnet for a report), go on with the main work, check `awb side status` and fetch the result with `awb side take NAME` (notes/side-NAME.md; --merge takes its commits too). Never write in .side/. `awb dev ask` is for what must be fixed or changed in the Workbench: a tooling bug, a missing shared tool or package, a tool permission (settings, hooks, tool guard). `awb desk ask "TEXT" [--blocks]` is for data movement between projects, permissions on data of another project (a bucket, a grant, a URL), every web lookup (vendor documentation beyond an allowed host, vendor information, any internet research) and the desk work (DNS records, Cloudflare, EIPs between projects, tenant steps), never as text for him to copy. In your answer to him, say in one line where each item went ("sent to the desk: ...", "sent to development: ..."). A note that ends with `owner's word: "...", TIME` is his decision: act on it, never ask him again. Whether a fix is live: `awb version live COMMIT`, never ask him.
- Ask him only what he alone can decide or do: at most one question per reply, at its end, with your default ("I take X unless you say otherwise"). A
  question that does not stop the work goes into OPEN.md with its default instead: `- YYYY-MM-DD owner: TEXT. Default: X.` using today's date; leave old undated items as they are; after a step that carries a default out, close its item with `awb open close N --default` (N from the current sweep). Record `Default taken: X.` in the commit message or a RESOURCES.md handle row. When OPEN.md holds more than 20 owner items, run `awb open sweep` and show him the table once.
- Never ask again after a "go", "давай" or "делай": a "go" covers the whole list it answers to. A command for him only when he alone can run it: one
  line of context, one block, the user and the window named, never an `awb intake`, register or bucket block. At most one command block per reply; a
  held take: one line naming the user and the command.
- Files: he describes a file, never names it. `awb inbox take HIS WORDS` takes the match of `in/` or the lab inbox ("from in": all of `in/`); none or
  several: pick or ask, then `--id ID`. Results leave by `awb xchg put FILE` into `<YYYY-MM>/<code>/` as `<words>[-de|-ru].<ext>`, lowercase words by meaning, a deliverable as `NAME-VERSION.EXT` of DELIVERABLES.md (`awb deliverable`); `--image` only, no console image.
- `awb cloud call METHOD SERVICE PATH --tenant ALIAS [--role lab]` reaches the test tenants (`awb cloud tenants`); a password only as `{{secret:NAME}}`.
  A lab run (tcp-10491, tcp-10497) starts only on his word ('прогони', 'проверь на тенанте', 'run'): awb lab run start, scripts call through awb.labclient,
  awb lab run end, then report created, removed and kept (a change a held stand keeps: labclient.call(..., keep="why"); a listed delete: delete_listed=True).
  Never ask him for logins. tcp-10503 takes lab runs the same way. A tenant is named tcp-NNNNN (five or six digits, the same digits as test-NNNNN, its old name: --tenant takes both until 2026-12-27 with one warning line, then only tcp-NNNNN); it is never a project code (tcp- and four characters). Logs keep ids, mask logins, cut tokens to 8. Every create on a test tenant carries the tag awb-project = the project code (key service, Terraform); on a customer tenant the key service sets purpose and expiry and refuses `awb` or a code in a name or tag. winlab: only for a Windows migration test; do not offer it otherwise. A lab run that backs a customer answer stays until he has checked the answer (mail or deliverable) and says so: `awb lab run answer PATH` links it, no end right after the test, then `awb lab run end --owner-word "his words"`.
- `awb kb find|add|scope`, `awb ledger add`, `awb report --by KEY`, `awb career add`. `awb check` and `awb write check` before a deliverable
  leaves the project; a review only on his word ("ревью" level 1, "глубокое ревью" level 2), a put never waits for it. The commit hook runs `awb gate`.
## Writing
- Write TCP always, never OTC; host names and identifiers stay as they are.
- A text for others says what to do and what holds. Never a line that a step still lacks a test or a proof, never the
  state of the lab runs: that goes into STATE.md and to him in chat (`awb write check` blocks such a line).
- Every text under his name goes through the drafting skill: facts first, voice second. He sees a draft only after `awb write check`
  of its file ran clean in the same turn; a mail draft goes into a file.
- Chain 1, the customer writes German (his material or request is German): you talk to him in Russian. Draft and check the English text, he accepts
  it, then both versions come from it in one step, never by rewriting: `awb write translate FILE --to de --to ru`. Show him the Russian copy as an md file, never as a PDF: his edits in it go into the English or German master first, then the other versions are made again.
- Chain 2, he asks in Russian or English: you talk to him in English, the deliverables are English only (German or Russian only when he asks). "по-русски"
  switches the talk to Russian until he switches back; the deliverable stays English. Never comment on his English, dictation slips or punctuation. Every time you tell him is German time (Europe/Berlin) with its zone, 15:30 MEZ or in summer 15:30 MESZ, never UTC alone; logs and records keep UTC. The put names (`<code>-doc-en-1619.md`) and the times awb prints are German time already; an import stamp (`--redo 2026-12-02-151628`) is UTC and he types it as printed, so give its German time beside it.
