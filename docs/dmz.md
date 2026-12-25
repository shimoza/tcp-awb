# Customer data: the entry check, inside and the exit check

What the harness does with customer data at the entry, inside a project and at the exit. Back to the [README](../README.md).

## Customer data

The Workbench runs on whatever model the architect's assistant uses. That model may be public. With a key to a
private model, customer data may go in and nothing needs to be hidden. On a public model the harness keeps live
customer data out of the model as far as it can:

- `awb import CODE` turns documents into working copies with a code (`CUST-XXXX`) in place of every registered
  name and a token (`[person 1]`, `[company 1]`, `[place 1]`, `[name 1]`) in place of every other name the rules
  recognise (the owner of the host, `owner_name` of the host file, is always the one token `[owner]`), without a stop and without a review. While it runs it prints `checking 13 files` and then one line per
  file (`file 3 of 13: F-XXXX, 0.8 s`) on standard error, with the file id and never a name. It also takes out bank data, tax ids, phone numbers, mail addresses,
  secrets and hidden text. The entry keeps registered names and real secrets only (DMZ 1, the owner's word of
  2026-11-25): IP addresses, host names, web addresses (the platform's endpoints included), hashes, UUIDs and tenant,
  domain or project numbers arrive as written, never a finding and never a token, so that a technical handover (Terraform,
  a Postman collection) stays usable. A technical word is never a name: `VMs`, `IPs`, `ECSs`, `VPCs`, `SGs`, an acronym
  or its plural, a hyphen compound in lower case such as `pre-shared-key`, the words of `rules/allowed-terms.txt` and
  the plural of a mixed-case abbreviation or product that `rules/stop-words.txt` or `rules/tech-terms.txt` holds
  (`TaurusDBs`). A product or service word of the rules files (the services of `rules/services.tsv` with their other
  names, the TCP services and aliases of `rules/dataset-aliases.tsv` and `rules/facts-mapping.tsv`, `rules/tags.txt`,
  the one-word terms of `rules/tech-terms.txt`) with an English or German ending (`EIPs`, `EIP's`, `the EIPs' IDs`,
  `Gateways`, `den Hosts`) is never a name, never a learned form and is cut off the ends of a name value (`Anna EIPs`
  wipes `Anna` alone); `Max` or `Min` before a product word, a number or a quantity noun (`- Max EIPs: 20`, `Max size
  1000 Mbit/s`) is the short form of maximum, no person (dev ask 2026-12-09-tcp-x7k2-1). A plain English word that is also a name or a place (`rules/name-words.txt`: amend, born, care) is a
  word in lower case, a learned form of one matches only capitalised where it stands as a name, and capitalised alone
  at the start of a line, a table cell or a sentence it is no candidate. A first name that is a whole item of a comma
  list of at least five products (Hive, Presto, ClickHouse, NAME, Impala) is a product (ask 2026-12-08-tcp-7zmx-1).
  A product or standard of these lists that is also a first name (a GPU generation, a language) right after a section
  number like `5.3` in a table cell or at the start of a line is a product too (ask 2026-12-16-tcp-bqxi-10).
  A word of the German or English lists (`rules/known-words-de.txt`, `rules/known-words.txt`, `rules/common-words.txt`
  and, where it is built, the local German list `/etc/awb/rules-local/de-words.txt`) and a product or vendor name (`rules/vendor-names.txt`, `rules/source-platforms.txt`, `rules/tech-terms.txt`) is
  never a learned form and a guessed name matches whole words only: a letter of any script, a digit or a hyphen next to
  it makes it part of a word, so `Grafikkarte` stays whole (B-090, ask 2026-11-26-tcp-6edq-2). A learned form of a
  person or company with five letters or more that no list knows and that the run never writes as a lower-case word is
  also found next to a hyphen, a digit or a change of case (`NAME-Umgebung`, `srv-name-01`, `NameNet`; G8 of the review
  of 2026-11-28). In a text whose language
  is German a run of capitalised words needs a first name of `rules/first-names.txt` in it, every German noun being
  capitalised (a run that opens with an organisation word such as `Stadt` or `Landkreis` is still a name). A German
  compound noun of two or three parts of `rules/known-words-de.txt`, of its section compound-parts and of the local
  German list (`Lieferantenportal`,
  `Mengenübersicht`, `Lagerleitstand`) is no name under a label, in a table cell, as a lone heading or around a comma;
  a word whose last part is a part of a surname or a place name (berg, mann, stein, hausen, stadt) and a word after a
  title, a salutation or before a legal form stay names (wipe-learn 2026-11-28). A noun of the German list stays in
  every case form (dative -n, genitive -s, plural -e, -en, -er, -n), also with an umlaut (`Endgeräten`, `Gebäudes`:
  the case form is looked up as written, not only with the umlaut folded) and as the last part of a compound of two
  list words in a talk (`Netzwerkabläufen`). The products of meeting tools and authenticator apps (`Teams`, `Zoom`,
  `Webex`, `Microsoft Authenticator`, `Google Authenticator`, `FreeOTP`, `Authy`) are terms of
  `rules/tech-terms.txt`, and a part of a compound product name of the platform (`Open Telekom Cloud`, `T Cloud
  Public` and the services of `rules/services.tsv`) is never a name, also where a speech to text heard one part
  of it a letter or two off (`Open Telecom Cloud`, `T Cloud Publik`; B-143). A BIC needs a
  country code of ISO 3166 at its positions 5 and 6 and is no dictionary word, so a chapter title in capitals is none.
  A paragraph or a list item of a docx is a heading only by a heading style, a picture leaves no empty `#` line and a
  docx with text carries no "no text layer" note. The line `wiped:` of the import and the table of `intake-report.md`
  use the same class words (person, company, place, name; the report says registered for a registered form).
  The report lists under Decisions why each code and token of the copies stands there (the rule or the pattern, the
  count and the file ids, never the value) and under Kept as written how many candidates a check kept as written,
  per reason (german-noun, technical-word, plain-word, keep-list, number-label); the import prints the kept ones in
  its line `kept as written:` (wipe-learn 2026-11-28).
  A folder given to `awb import CODE DIR` (and `awb start --from DIR`) is a tree: each copy carries the path of its
  file below the folder in the line `- path:` under the kind, wiped like the content (a piece that is a name becomes its
  token, a registered form its code) and then word by word: a learned form glued into a piece and a capitalised word
  that no list knows become tokens (G6 of the review of 2026-11-28), and `intake-report.md` lists the paths under
  `## Paths`. The private report keeps
  the path as written and `--redo` writes the same path again; a path in which the final check still finds something
  reads `withheld, see the private report` (ask 2026-11-27-tcp-7c7b-1).
  A source package (a ZIP or tar.gz of a Terraform or other repository, dev asks 2026-12-10-tcp-bqxi-17 to -20) is a
  normal case. Members below a tool folder (`.git`, `.terraform`, `node_modules`, `__pycache__`, `.venv` and the like)
  are skipped before any limit counts and listed in the notes with their counts (`tool folders skipped: .git 198
  member(s)`). Binaries, lock files above 256 KB and members above 16 MB are listed and not copied. Every text member
  (`.tf`, `.tfvars`, `.hcl`, `.md`, `.yaml`, `.json`, `.py`, `.sh`, `.ps1`, `.txt`, `.toml`, `.tpl`, `.j2` and the like)
  gets its own wiped copy in `<file id>/` next to `<file id>.md`, with the folder tree of the package; each path is
  wiped like a folder import and each copy passes the final check on its own, so one member with a finding is withheld
  alone. `<file id>.md` keeps the listing, the notes and the text of the other members. `awb inbox take --outbox` of
  the project puts the folder into `input/<file id>/` (one name check over all its copies; a redo replaces it).
  `.tfvars` and `.hcl` are read as Terraform code, so only their strings and comments are wiped. One archive tree lists
  up to 20000 members and unpacks up to 512 MB; the zip-bomb and path guards stay (a member with `..` or an absolute
  path gets no copy in the tree). While a package runs the owner's terminal shows the stage and the members, at most
  one line a second (`F-XXXX reading: 812 of 3000 members`, then `checking`, `paths`, `wiping`, `checking copies`).
  A take of a project (`awb inbox take`) waits up to 30 minutes for the intake; a take that fails leaves the file new in
  `in/`, so the next take runs it again, and a take of a file whose intake still runs says so.
  Inside a kept host name or web address, and inside a backtick span, two forms still become tokens (ask
  2026-11-27-tcp-7c7b-3): a first name of `rules/first-names.txt` as one label or one dash part of a host name
  (`NAME-dev`, `build.NAME.HOST`; the rest of the host stays) and the account of a code-host address
  (`github.com/ACCOUNT/repo`, `gitlab.com/ACCOUNT/...`, `codeberg.org`, `bitbucket.org` and the like). A first name
  that is also a word (Anna, Max) counts only next to a host role word such as `dev`, `lab` or `laptop` or a host
  number, so `max-age` stays; a file name, the top-level label and the platform's own hosts are never read; a page of
  the code host (`features`, `explore`), a public organisation (`hashicorp`, `opentelekomcloud`) and a known word are
  no account.
  A text the rules read as a talk (time stamps of speakers or many spoken words, `awb/intake/wipe/talk.py`) is read
  more strictly: one capitalised word no list knows is a name there, a surname that is an everyday word follows its
  person, an everyday word of `rules/talk-words.txt` at the edge of a name stays in the text.
  In running speech (a meeting transcript, the notes of a call) a name often has no shape of its own, so the words
  around it are read (the sweep of 2026-12-05, asks 2026-11-30-tcp-xjg4-1, 2026-11-30-tcp-bytg-15 and -17). A person:
  a first name of `rules/first-names.txt` next to a word of the sentence that is no name (after the word that opens
  the sentence, before a German particle, with a genitive s), a capitalised word no list knows after a noun of a
  person (`mein Kollege X`), as the contact (`Ansprechpartner ist X`, `X ist im Urlaub`), in a sentence about talking
  to somebody (`mit X telefoniert`, `talked to X`), before a relative clause about a person (`X, der kennt das`) and
  with an English possessive before a thing a person has (`X's script`), a mail address said in words (`first dot
  last at company dot de`, its domain word is a company) and a handle `@first.last` as one person. A surname after its
  cue (`my last name is X`, `last name is X`, `mein Nachname ist X`, `Nachname X`, `моя фамилия X`; a word in no
  list) is a person and takes the token of the person its sentence names (`I am X, my last name is Y`). A first name
  the speech to text heard as an ordinary English word is a person where the same word stands at least three times
  in a place of address (`thanks, X.`, `hi X,`, `danke X`, `X, can you`, `X, kannst du`, `..., X?`) and nowhere
  else in the text; one or two such places change nothing. After `Herr` or `Frau` the words up to the end of the
  clause, three at most and one in lower case, are the person (`Frau x y`, a surname the recognition made of words;
  not after an article or a possessive, never `Frau ist krank`). A company: one or
  two words no list knows before `IT` (`X IT`, `X-IT`, a name the recognition split in two, in a German text also in
  lower case; `Konzern-IT` and `Schatten-IT` are words and stay), one to three words in no list after `arbeitet
  bei`, `ich arbeite bei`, `works at`, `I work for`, `I am with` or `lead ... at` (a registered form keeps its code),
  the domain label of an internal host name (`srv01.X.local`, also `.intern`, `.internal`, `.lan`, `.corp`;
  the host itself stays) and the domain of a Windows account (`X\account`). A place: the word after a site word
  and in, bei or near (`das Rechenzentrum in X`, `the data centre in X`) and the name next to `Hotel`. A short line
  right above a list in notes is read like a heading, so a name over a block of action items goes also where the
  notes carry no marks. A word of a list is never taken by these rules: a product in the same sentence stays.
  In a code file (`.py`, `.sh`, `.ps1`, `.tf`, `.yaml`, `.json`, `.sql`, `.bat`) names are guessed in its prose only:
  comments, docstrings and string literals that read like text. A key, an identifier, a column list, a SQL statement, a
  regular expression or a property name keeps its words; a registered form, a mail address and a name the import
  learned from prose, written capitalised as a word of its own, still go there. So the copy of a code file still runs.
  A code file with no name and no secret in it comes through as written (the sweep of 2026-12-05, ask
  2026-11-29-tcp-7c7b-2): the two lower-case speech rules are off in the prose of a code file, a command and its
  subcommand in a usage text (`tool sub --flag`) are no company, a message about a secret (`"the token: %s"`,
  `"no secret: pass rm the folder"`) holds none and its line is not removed, and a login label is a field only
  at the start of its line (`the name: one of ...` in a sentence lists no logins), two machine words glued
  (`sqlbackup`) are no login, a template reference (`{{secret:NAME}}`) holds no secret and two ids of one series
  (`KB-ABCD, KB-EFGH`) or a font list are no "Last, First".
  A literal is a SQL statement only with a second keyword or a mark of a statement ("Update for Herr NAME" is a
  sentence), a quoted value inside a statement is prose, a placeholder (`${name}`, `%(name)s`) cuts a literal and the
  sentence around it is read, and the private report says `left in data: N guessed name(s)` for a code file in whose
  data literals the rules still read a name (G7 of the review of 2026-11-28); a copy of more than 100000 characters
  is not counted and the report says `left in data: not counted` (B-141).
  In code a learned name counts only capitalised (asks 2026-12-09-tcp-7c7b-1 and -2): a column, a host, an id, a
  service user and a module path in lower case keep their words, also in a comment and in a SQL statement in triple
  quotes. In a data literal a word glued by a hyphen or a slash stays (`tok-Name`), the fields of an f-string are code
  and a base64 value that decodes to text with nothing to wipe stays as written. A path token glued by a hyphen takes
  the form `wiped-person-1` (an id of `[a-z0-9-]`, `setup-wiped-person-1.sh`), one glued by an underscore or alone
  `wiped_person_1`. The final check reads each comment, docstring and prose literal on its own, as the wipe does, so
  a comment line is never a Markdown heading of the copy.
  Every copy is checked against three rules after the wipe (`awb/intake/copycheck.py`): a Python copy still parses
  whenever the original did and a JSON copy too, a script of another kind keeps its lines and their indentation, and
  every token is written once and whole. A copy that breaks one is still written, with a note `copy check: ...` in
  its head and in both reports: do not run it, send the note with `awb dev ask`. A fourth rule is a check of names:
  a registered form or a plain form of your blocklist that starts a word of a heading (a Markdown heading, an
  underlined title, a bold line, a lone short line), in capitals, glued to a hyphen, a product word or a digit or
  spread out, withholds the copy with the class `heading`, so a name the wipe missed in a heading is never silent.
  A plain blocklist line (a name between its boundaries, `\b`, `(?i:...)`) is found in a copy the way a registered
  form is: in any case, glued and spread out; the commit gate still reads your lines as you wrote them.
  The owner console (Projects, Pictures) shows the held pictures to the owner alone: one picture per answer, no-store, kept
  in no file, log or status; it travels through the tunnel to his browser as an original he uploads does. The materials
  service checks and marks, the project adapter lands the picture. On the terminal
  `awb images release CUST-XXXX FILEID N... [--project CODE]` puts a released picture into `input/FILEID-img/` of the
  project and the take note says so; a PNG or JPEG member of a package is held the same way (also with --trusted) and
  lands there at its wiped path in the tree of the package; the commit gate of a project checks no content (DMZ 3), so it can be committed. A
  script line that only reads or sets a variable (`pm.environment.set("token", pm.response.json().access_token)`,
  `const ak = pm.environment.get(\"access_key\")` inside a JSON string, a header built from a variable, `{{token}}`,
  `$env:TOKEN`) is no secret; a literal password or key still is `[secret]`, also in quotes escaped inside a JSON
  string (`const password = \"...\"`). A description, summary, note or comment field is prose: a value after a
  password or key word there is cut only when it has the shape of a secret (letters with a digit or a symbol, or
  twelve letters or more in mixed case), so a product name after the word password in a description stays
  (tcp-x7k2). The same entry rules hold for
  `awb import --paste`, `awb paste`, `awb material add`, `awb start --from`, `awb inbox take`, the bucket folder `in/`
  and the console. The laptop clean (`awb clean`) is another zone and keeps its tokens. What the rules do not recognise passes (a first name alone in prose, a name in a picture),
  and the limits are written down. It is tested with 1,188 invented cases of structured data and written forms and
  405 cases of unregistered names in mails, transcripts, decks, code, tables, German and Russian text
  (`calibration/redteam/`).
- Inside your own assistant session (desk or development, UX10) two forms run: `awb import CODE --trusted DIR|FILE...`
  (a folder gives every regular file of it and its subfolders) and `awb import CODE` of the bucket folder `in/`, never
  the vault inbox. `--customer`, `--review`, `--redo` with a FILE or `--trusted`, `--paste`, a FILE without `--trusted` and a customer whose
  forms are still to be typed stay in your own terminal; the work user is refused every import.
- `--trusted` is the trusted fast path (`awb/intake/fastpath.py`, the owner's word of 2026-12-10): you vouch that the
  material holds no unknown name, so no name is guessed. Every member, text and code alike, gets the registered forms
  and the plain forms of your blocklist replaced (one compiled search per run: exact, in any case, standing as a word
  of its own), secrets as in wipe mode, mail addresses, phone numbers and home paths. No detection, candidate rule,
  learned form, heading rule or prose view of code runs, so a name the register does not hold stays as written. One
  cheap step is the exception (dev ask 2026-12-10-tcp-bqxi-26): the person rules of a listed first name and of a title
  read the comment text of a code member, never its code, and wipe the names there. A secret value that is a reference
  (`${VAR}`, `$(cmd)`, `{{ .Values.x }}`, `lookup(...)`, `var.x`, an IAM action name, a key name alone) stays. The
  final check reads the registered forms (also glued into an identifier or spread out), the blocklist and the secret
  classes and withholds that member alone. The folder tree, the progress line and the limits stay as they are; the
  report says `trusted fast path: no names guessed` in its head. A package of 1500 text members with a few files of
  1 to 2 MB takes under a minute: the steps that read a text alone run in worker processes, one per CPU.
- `awb import CODE --paste [--kind mail|transcript|table]` is the same door for text you copy from a mail client, a meeting tool
  or a spreadsheet (work profile: a pasted mail with a signature, a pasted transcript or an Excel extract was the usual
  slip). The text comes on standard input (`pbpaste | awb import tcp-xxxx --paste`) and is never printed. A secret refuses the
  whole paste with its class and line. A mail loses its signature and its quoted chain headers as a whole, a transcript keeps
  its turns as `[person 1]`, `[person 2]` and its timestamps, a table keeps its columns and loses the columns of people and
  mail addresses. The copy lands in the outbox as `mail-<date>-<n>.md`, `transcript-<date>-<n>.md` or `table-<date>-<n>.csv`. A
  text you wrote yourself is still your brief and goes into the chat.
- `awb material add [--kind mail|transcript|table|note] [--title WORDS]` keeps text that holds no name at all, without leaving
  the project session. Write `material:` and the text in the chat; the session pipes what follows that word, unchanged, to
  the command inside the project folder and reports the one line it prints (the file name). The text passes the secret scan, the
  home-path rule, your blocklist and the name check through the check socket of the work user. A hit of any of them (a
  secret, a name, a mail address, bank data or a phone number; an IP address, a host name or a web address is no hit) refuses the whole text with its class and line, never the value, and nothing is
  written. On a pass the text lands in `input/` of the project as `note-<date>-<n>.md` (`mail-`, `transcript-` with `.md`,
  `table-` with `.csv` by kind) and one line goes to the ledger. Nothing is wiped or rewritten, so a text that may hold
  names still goes in through `awb import CODE --paste` in your own terminal, which stays as it is.
- `awb clean FILE --project tcp-xxxx --kind docs|logs` does the same anonymization on the owner's laptop before
  anything reaches the host, offline, and `--put` drops the clean copies into the project's `in/`, where the timer
  of `awb import --auto` takes them with `--trusted` (see "Clean material on your laptop first").
- The register of names lives in a vault on the owner's side. The sealed setup runs every session as a separate
  system user that cannot read it.
- Seven hooks watch every prompt, every written file, every file or shell call and the start and end of every
  session. They read no content inside a project (DMZ 2, the owner's word of 2026-11-25: the checks stay at the entry
  of customer material and at the exit of the public repositories). A prompt, a paste, the result of a background
  agent or a CI event passes with names, addresses, mail addresses and passwords; the prompt hook refuses one thing, a
  private key block (`BEGIN ... PRIVATE KEY`) or an access key pair (a key id next to its secret), because it would
  leave the host for the model, and a check that cannot run never refuses. A file written inside a project is not
  checked for names or secrets and not masked; outside a project folder the write hook keeps its name and secret
  checks. The start and the compaction show SCOPE.md, STATE.md, OPEN.md and the pinned block as written. The writing
  check of a deliverable (banned words, vendor names) and the bidi override stay.
- The commit gate runs no content check inside (DMZ 3, the same word of 2026-11-25). A commit in a project folder (an
  ask project too), in a build clone and in the working copy of the public repository `tcp-awb` passes with names, IP
  addresses, UUIDs, hashes, tenant numbers, home paths and keys; its hooks run `awb gate --staged --inside` and
  `--message --inside`. Three things stay there because they are no content: a co-author line that names an assistant
  (the commit-msg hook of a project takes it out), an item of a project's `OPEN.md` without a date and a text file over
  8 MiB. A commit of the public repository is checked at its push: `pre-push`, the push of `main` by the runner and
  the merge message of `awb pr take` keep the registered names, secrets, private keys, tokens, home paths and your
  blocklist, and never report an id (32 hex, a UUID, a tenant, domain or project number), an address or a host name.
  The runner's prompt, its result lines (subjects, test ids, the end of the suite log) and the deploy check no content.
- Hook notes stay in the session (Q-0005, U6 of 2026-12-21): the start of a project session tells it that every
  note of the hooks (a notice, a release line, a receipt, a request, the reason a reply was held) is for the session
  only. It acts on them and keeps what is worth keeping (a lesson, a commit, a guard note) in `STATE.md` or `notes/`
  of the project; its reply to the owner carries no hook notes and no `Notes: ` line. A prompt that is
  an interim agent or background task notification gets no note, and neither does the stop after it: the notes
  wait for the next prompt or stop. The checks and blocks run on a notification as on any prompt.
- The prompt, stop and pre-compact hooks count frictions (Q-0024): one line per event in `<shared>/ux/events.tsv`
  with the UTC time, the user kind (owner or work), the session kind (project, development or desk), the project
  code or `-` and a class. A prompt that passed its checks gets the class of the first phrase of
  `rules/ux-phrases.tsv` it carries (status question, nudge, repeated rule, bare yes, pasted block), matched in
  memory only; one that matches nothing writes no line. An event equal to the last line within two seconds (the
  same user, session kind, project and class) is the same event from a hook that ran twice: it is not written and
  `awb ux report` leaves such owner pairs of the past weeks out. The stop hook writes `held-draft` or `held-note` when it
  holds a reply, the pre-compact hook `compaction`. A counted line never carries a word of the prompt and calls no
  vault. See "Counted frictions" in [owner-guide.md](owner-guide.md#counted-frictions).
- A development session (a checkout of this repository, no project folder) does not end a turn on its own next step:
  the stop hook reads the reply and holds it once, with one line on stderr, when its last paragraph carries a phrase
  of `hooks.NEXT_STEP_PHRASES` ("следующее по плану", "теперь чиню", "начинаю с", "жду проверку", "next:", "i will
  now" and the like, whole words, case ignored) and the reply names no step for him (no line "Твои шаги:" or "Your
  steps:" with text other than "нет" or "none"). The line says to do the step now, to wait on a build task or check
  with `awb build wait ID` in the background so the app wakes the session and to end the turn only on a step that is
  his. Two more replies are held the same way (the replies before the nudges of 2026-11-27): one that says it waits
  for running work (`hooks.WAIT_RE`: "как только ... закончится", "когда закончат", "пока идёт") while a build task,
  a check or a deploy of the events file runs, also when it names a step of his for later; one whose last paragraph
  ends on a yes or no question about housekeeping (an archive, a clean-up), which goes into the final report.
  The hold is a `held-note` event; `stop_hook_active` lets the next stop through. Project and desk sessions are
  not read.
- A session on the sealed host starts only when every guard answers: the hooks, the commit gate of the project, the
  vault daemon, the key service, the installed rules and the host mode. Its context opens with "guards: 6 of 6
  active"; a missing guard refuses the start and every prompt with one line that names it. `awb board show` counts
  the sessions refused today.
- A tool guard keeps a session inside its project: a file or shell call that reaches another project, the client's
  folder, a key folder or the session records is refused before it runs and logged. The shell part reads the command
  line as the shell splits it and refuses a path it cannot read (a variable, a quote or an escape inside it, a cd it
  cannot follow), so a path a program builds at run time still gets past it; the guard keeps an honest session in its
  lane and is no fence against a hostile one. Text is no path: a / of a sed or awk program, of the pattern of a grep,
  egrep, fgrep or rg (a URL or a regular expression with slashes, the value of `-e` and of `--glob`), of a quoted
  sentence or of a here-document body passes, and text is refused only when it names a place inside a refused one;
  the files a search names stay paths. A loop
  `for f in ch1/en.md ch2/de.md; do sed -n 1,5p "$f"; done` passes when its body passes for one path; a list item
  that is a variable or a substitution is refused when the body hands a computed word to a program that may read a
  path (a counter loop or an echo loop passes), an absolute item outside /tmp and /var/tmp, a home path and a `..`
  are refused. The Workflow tool
  runs only the Workbench's own `review.js`, `request-check.js` and `final-check.js` of the installed code, by
  their scriptPath.
- Knowledge base first (task KF): when a prompt starts a new task (the first prompt of a session, a prompt after
  more than two hours of silence or one that names a run, a customer question or a deliverable, such as "прогони",
  "run" or "проверь"), the prompt hook adds "Known from the knowledge base (N facts on this topic ...)" with the
  closest facts of `awb kb find` to the prompt and to SCOPE.md, at most ten and about 1500 characters, once per task.
  After the facts, under "Learned in other projects (leads, not facts)", it adds at most three lesson cards of
  `awb kb pattern` whose words match the prompt, never a card of the project of the session itself or one past its
  best-before. When the base cannot be read it adds nothing. `awb review claims` marks each claim in kb.tsv as known before the
  work or not; the final check carries the same yes/no column, so you see what was known and what is new.
- A gate checks every commit for names, secrets, home paths and the owner's blocklist. A text file over 8 MiB is
  refused at once as `too-large`, unscanned; a large lab log keeps its full text out of git (see lab runs). The lab
  log writers write the home folder part of a path as `~` (`/home/<user>/x` as `~/x`, `C:\Users\<user>\x` as `~\x`),
  so a lab log and its summary pass on the first try. A script under `evidence/` of a project may name the home of
  the work user (`/home/<work user>/tcp-xxxx/...`), where its lab runs read and write; any other home and every
  other file keep the rule. A workbook (`.xlsx`) is read and checked like a text: its cells, formulas, sheet names,
  comments, defined names and document properties; it stays `opaque` when it cannot be read safely (a zip bomb,
  too many parts, bytes outside its parts, a macro, an embedded object or picture, an external link or data
  connection), and a `.xlsm` stays opaque. A fact id (`KB-Q7M4`) or a file id (`F-Q7M4.1`) of the
  Workbench is never read as a name, also when its four letters spell a registered acronym. The commit-msg hook of
  a project takes a `Co-Authored-By:` line naming Claude and a "Generated with Claude Code" line out of the message
  and says so in one line, instead of refusing the commit; every other finding of the message still refuses it. The
  Workbench's own `hooks/commit-msg` and the build hooks still refuse such a line. Customer material is
  checked once, at the entry; a put after it never refuses a file and replaces only its secrets with [secret]
  (task GT). `awb close` still writes the fingerprint of a closed project (sha256 and salted word hashes, no
  text) and pins its hash in the vault.
- The name check learns from its false positives without your marking anything. Every block of
  the gate, `awb check` and `awb import` is recorded inside the vault (`<vault>/log/fp/`, yours alone); the work side
  keeps the count and the class only. Each night `awb check learn` (the timer awb-check-learn.timer) takes a blocked
  host name, id, error code, status line, path, timestamp or service name for harmless when it stands in the public
  corpus (the mirrors, the kb, rules/tech-terms.txt, rules/common-words.txt) or fits a log rule, and keeps it
  blocked when it carries a first name, a title, a legal form, a registered form or a person's name. A learned entry
  relaxes one exact string of one class (web address, IP, MAC, phone), never a name, a mail or a secret. Before the
  list changes, the planted names and the red team wipe pack run against it; one planted name that would pass drops
  the change. Once a week one line of counts reaches you by mail. `awb check allow WORD` releases a word by hand and
  `awb check allow --list` shows the list, in your own terminal only.

These checks are a safeguard, not a guarantee. The architect stays responsible for what goes into a session. Give
the model only technical tasks and keep them simple: a detailed description of a customer's project carries metadata
(region, sector, size, dates, applications) that can identify the customer even without a name and that can break
data protection law.
