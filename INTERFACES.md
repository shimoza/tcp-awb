# Interfaces of the first release

Every module below is built against this file. A builder may add private helpers, never change a public
signature without a note in `build/PROGRESS.md`. Runtime code: standard library plus the poppler command line
tools. Test code may use python-docx, python-pptx, openpyxl, reportlab (all installed in `.venv`).

Ground rules for every module:

- What must never enter a commit beyond names, secrets and home paths is the owner's own list: the local blocklist
  of `awb/gate.py` (`/etc/awb/blocklist.txt`, `~/.config/awb/blocklist.txt`), never part of the repository. The
  test names live in `tests/fixtures.py` and are invented, the test blocklist in `tests/blocklist.txt`.
- Error messages, log lines and reports on the public side never carry a registered form, a matched value or a
  line of the register. They carry codes, classes, counts, file ids, positions.
- A failed read is `unreadable` or `failed`, never `ok` with empty text.
- Every module has tests in `tests/test_<module>.py` that would fail if the module was replaced by a stub.

## Already written (read them): `awb/config.py`, `awb/codes.py`, `awb/register.py`, `awb/normalize.py`, `awb/matcher.py`

Places (`awb/config.py`): `~/tcp-awb` the repository, `~/tcp-shared` what sessions share (project register,
ledger, outbox), `~/tcp-vault` the intake side (register, inbox, originals, private reports, log), projects as
`~/tcp-<code>`. Tests point all three at a temporary folder through `AWB_SHARED`, `AWB_VAULT`, `AWB_PROJECTS`.

## `awb/register.py`

The register is a TSV file with a fixed header and one line per written form:

```
code	kind	form	added	status
CUST-Q7M4	CUST	<full legal name>	2026-09-22	active
CUST-Q7M4	CUST	<short form>	2026-09-22	active
CUST-Q7M4-PERS-1	PERS	<first and last name>	2026-09-22	active
```

```python
@dataclass(frozen=True)
class Entry: code: str; kind: str; form: str; added: str; status: str   # status: active | retired

class RegisterError(Exception): ...   # message carries line number and reason, NEVER the line content

def load(path: Path) -> list[Entry]
    # strict: header exactly as above; every other line has exactly 5 tab-separated fields; no blank lines
    # inside; no comment lines (a line starting with # is an error); code matches codes.PLACEHOLDER_RE;
    # kind == codes.kind_of(code) for top-level codes, or the sub kind for sub codes; form non-empty, stripped,
    # no tab, no newline, no '(' ')' '[' ']' '|' '#' (free text and notes are refused on purpose);
    # added is an ISO date; status in {active, retired}; the same (code, form) twice is an error.
    # Missing file -> empty list. Unreadable file -> RegisterError.
def save(path: Path, entries: list[Entry]) -> None       # atomic write, file mode 0o600, parent 0o700
def add(path: Path, code: str, kind: str, form: str, added: str | None = None) -> Entry
def retire(path: Path, code: str) -> int                 # marks all forms of the code retired, returns count
def codes(entries) -> set[str]
def next_code(entries, kind: str) -> str                 # codes.new_code with the existing set
def forms_for_matching(entries) -> list[tuple[str, str]]
    # (variant, code) for ACTIVE entries only. Variants generated per form: the form itself; umlauts
    # transliterated both ways (ä->ae and ä->a, ß->ss); genitive (+s, +'s, +’s) when the form does not end
    # in s; the form with any whitespace run collapsed. Sorted longest variant first. Retired forms are not
    # matched (they are kept in the register only so that the code is never reused).
```

## `awb/normalize.py`

```python
@dataclass
class Normalized:
    text: str
    to_original: list[int]     # to_original[i] = index in the original text of normalized character i
                               # (for an inserted character: the index of the nearest preceding original char)

def normalize(text: str) -> Normalized
    # NFC; remove U+00AD, U+200B, U+200C, U+200D, U+FEFF; U+00A0 and other Unicode spaces -> ' ';
    # rejoin hyphenation at line end ("Logis-\ntik" -> "Logistik") only when both sides are lowercase
    # letters or the right side is lowercase; decode HTML entities (&auml; &#246; &#xF6;) and
    # URL-encoding (%C3%B6) into the character; CRLF -> LF. Positions are tracked through every change.
def original_span(n: Normalized, start: int, end: int) -> tuple[int, int]
```

## `awb/matcher.py`

```python
@dataclass
class Span: start: int; end: int; cls: str; code: str | None = None; form: str | None = None
    # positions in the NORMALIZED text; cls is 'name' for register hits, or a DATA_KIND lowercase for patterns

class Matcher:
    def __init__(self, forms: list[tuple[str, str]]): ...   # from register.forms_for_matching
    def find(self, text: str) -> list[Span]
        # case-insensitive; boundary = not preceded and not followed by a letter or digit (underscore, dot,
        # slash, hyphen, quote, bracket all count as boundaries, so file names and identifiers match);
        # any whitespace run inside a form matches any whitespace run (including a line break); longest
        # variant first; no overlapping spans; also matches a form glued as CamelCase or lowercase inside
        # an identifier when the form has at least 5 letters (for example a lower-case glued name followed by -backup, or a CamelCase name followed by digits):
        # a lower-case, space-free variant of each such form is searched without the boundary rule.
    def replace(self, text: str, spans: list[Span], token) -> str   # token(span) -> str, applied right to left
def public(spans: list[Span]) -> list[dict]     # [{"start":..,"length":..,"cls":..}] and nothing else
```

## `awb/patterns.py`

```python
PATTERNS: list[tuple[str, re.Pattern, Callable[[str], bool | int] | None, re.Pattern | None]]
    # (kind, pattern, check, label). kinds (from codes.DATA_KINDS): MAIL, URL, IP (v4 with optional /cidr, and v6),
    # MAC, IBAN (any separators, length and mod 97 per country), BIC, VAT (thirty countries), PHONE (international,
    # 00, national), HRB, TAX. The check returns True, False or the end of the value inside the match (an IBAN is
    # cut at the length its country announces). The label (IBAN:, BIC-Code:, mac, Steuernummer) proves the value and
    # is not part of the span. Since 2026-09-27 the shapes of calibration/redteam-2026-09-27.md are in.
KEEP_IP: list of prefixes never replaced: 169.254., 100.125., 100.64., 0.0.0.0, 127., 10., 172.16-31., 192.168., 255., ::1, fe80:,
         198.18., 198.19., 224.
ALLOW_DOMAINS: loaded from rules/allow-domains.txt (well-known vendor documentation hosts only; never a customer)
_TLD_SET: every country code and the common generic names; _FILE_SUFFIX_TLDS (py, sh, md, tf, so, ai, zip ...) need
         a host of two labels in front, and a short capitalised word with two letters behind a dot (Tel.Nr) is no host
def find_structured(text: str) -> list[Span]   # cls = kind.lower(); URL/domain spans skip ALLOW_DOMAINS;
                                               # bare domains (a host name under a known top-level domain) count as URL;
                                               # runs over a view (_view) with markup inside a value taken out, letter
                                               # spaced runs closed up and the border between two table cells read as a
                                               # space, and reports every span at its place in `text`
```

## `awb/extract/__init__.py` and `awb/extract/{office,pdf,mail,archive,text}.py`

```python
@dataclass
class Extraction:
    path: Path
    kind: str          # text, html, csv, json, docx, xlsx, pptx, odt, ods, odp, pdf, eml, mbox, msg, zip, tar, image, unknown
    state: str         # ok | unreadable | unsupported | failed
    text: str          # what goes into the sanitised Markdown output (body, tables as Markdown tables)
    detect_text: str   # everything detection must see: text + headers/footers + comments + metadata +
                       # hidden sheets/columns + formulas + defined names + sheet names + member names
    meta: dict         # title, author, creator, last_modified_by, company, subject, dates, page_count ...
    notes: list[str]   # human notes without values: "page 3 has no extractable text", "2 comments dropped"
    children: list["Extraction"]   # members of an archive

def sniff(path: Path) -> str        # by content: %PDF, PK.. (then inner names: word/, xl/, ppt/, mimetype),
                                    # OLE header D0CF11E0 (-> msg/doc/xls: unsupported), PNG/JPEG/GIF (image),
                                    # gzip/tar, UTF-16 BOM, else text if decodable else unknown
def extract(path: Path, depth: int = 0) -> Extraction   # dispatch; archives recurse up to depth 3
```

- `office.py`: read the zip directly (no python-docx at runtime). docx: paragraphs with runs joined, tables as
  Markdown rows, headers, footers, footnotes, comments (with author), core.xml and app.xml properties,
  tracked changes text (w:del and w:ins both go to detect_text). xlsx: every sheet incl. hidden, every cell
  incl. hidden columns, shared strings, inline strings, formula text AND cached values, comments with author,
  defined names, sheet names, headers/footers. pptx: slides, notes, comments. odt/ods/odp: content.xml,
  styles.xml (headers/footers), meta.xml.
- `pdf.py`: `pdftotext -layout` for text, `pdfinfo` for metadata, per-page text via `pdftotext -f n -l n`;
  a page with fewer than 40 characters of text is noted as "page n has no extractable text, review the
  original", and a file whose pages ALL have none is state `unreadable`. Missing poppler -> `failed`.
- `mail.py`: `.eml` via the standard library `email` package: all headers (From, To, Cc, Bcc, Reply-To,
  Subject with RFC 2047 decoding, Message-ID, Received, X-Originating-IP), body parts decoded (base64,
  quoted-printable, a charset label corrected when it does not fit the bytes), the preamble and the epilogue
  of a multipart, text/html stripped to text, attachments and inline uuencoded blocks extracted to a
  temporary folder and passed through `extract` as children. `.mbox` (also found by content) -> kind `mbox`,
  split at its "From " lines, every message a child of kind `eml`. `.msg` -> state `unsupported` with a note.
- `archive.py`: zip and tar(.gz): member names go to detect_text (names carry names), members extracted to
  a private temporary folder (mode 700, removed afterwards) and passed through `extract` as children.
  A zip bomb guard: stop above 200 members or 200 MB.
- `text.py`: encoding by BOM, then UTF-8, then UTF-16, then Latin-1; html tags stripped; a base64 block of
  40+ characters inside a text file is decoded and its text appended to detect_text with a note.
- Images: state `unreadable`, note "image, no text layer, review the original". Never scanned as text.

## `awb/intake.py` and `awb/report.py`

```python
@dataclass
class IntakeResult:
    customer: str; outputs: list[Path]; public_report: Path; private_report: Path; states: dict[str, str]
    unsealed: int = 0; wiped: Counter        # token word (person, company, place, name) -> replacements
    held: list[str]                          # file ids the final check withheld; their originals stay
    pictures: int = 0; reviewed: int = 0; candidates: int = 0
    kept: Counter                            # reason -> candidates and numbers the checks kept as written
    blocked -> False                         # a property: wipe mode never blocks

def run(files: list[Path], customer: str, p: config.Paths, *, review: bool = False, edit=None, confirm=None,
        redo: dict | None = None) -> IntakeResult
def run_text(text: str, customer: str, p: config.Paths, shape, write, *, label: str, kind: str, screen=None,
             held=None) -> IntakeResult
```

The intake is a package (F1 step 8): `awb/intake.py` holds the run and is the door to its parts in `awb/intake/`,
`engine.py` (`_Engine`, `IntakeError`, the candidates, `_body_hits`), `keep.py` (the keep list) and `wipe/` (the
candidate rules by family). Every name of a part answers through `awb.intake` (`awb/parts.py`; `parts.join(...,
classes=True)` also gives a class of a part the old module as its `__module__`, as before the split).

`run_text` takes one text the way `run` takes one file without an original (the paste door, `awb/pastein.py`): the
self-test, `screen(text)` (the door's refusals; it returns what `shape` takes), the vault lock, the customer, an
engine with the register and the keep list, `shape(engine, screened) -> (body, reader, counts, notes, size)` (the
copy, the text a reader sees of it or None, the replacements per class, the notes, the size), the final check over
the copy and the reader's text (`held(classes)` is raised, nothing written), `write(outdir, body) -> Path`, the two
reports; a failure of the reports removes the copy. No `intake_counts`.

Steps, in this order (wipe mode, T4 of 2026-10-08):

1. The self-test (`selftest()`): the planted cases of `awb/planted.py`, the wipe cases, the control terms and the
   self-test's customer inside a company shape. Nothing is read before it passed.
2. `customer` is an existing CUST code, or `new`, which creates a code with `register.next_code`.
3. Every file gets a file id `F-<4 base32>` (with `redo` the file id it had); the ORIGINAL FILE NAME is treated as
   text: it is scanned, teaches no form and never names an output.
4. `extract` (archives and mail attachments recursively, calendar lines unfolded). Detection per extraction: the
   matcher and `find_structured` record their hits; the candidate rules of `awb/intake/wipe/` run and the run learns
   the forms of every person and company they find (`wipe.learn`). No stop. With `review` the run first stops once
   (`_review_stop`: a private report with the candidates, nothing written), `candidates.review` sorts them, then the
   run goes on with the register and the keep list of after the review.
5. Sanitising, up to four passes: registered spans by their code, structured spans by a DATA token, candidates and
   learned forms by a token of their class (`[person 1]`, `[company 1]`, `[place 1]`, `[name 1]`, numbered per run);
   every mention of the owner of the host (`owner_name` of the host file, AWB_OWNER_NAME on a laptop) by `[owner]`;
   a `[company]` token right after the customer code merges into the code. Write `<shared>/outbox/<CUST>/<file
   id>.md` with a small header (file id, kind, state, notes) and the sanitised text (`redo`: replaced).
6. The final check of every output, before and after writing: the matcher, `find_structured` and the second check
   (registered variants and learned forms) over the whole text, the candidate rules and the learned forms over the
   body (`_body_view`: never the header lines), the learned forms also over the body with marks and table borders
   as spaces. A hit deletes the output, state `failed`, the file id in `held`, the original stays in the inbox.
7. Originals: moved (not copied) to `<vault>/originals/<CUST>/<file id><original suffix>`, only after step 6 passed
   (not with `redo`: they are in the vault already). Pictures held (`awb images`).
8. Reports. Public (`<shared>/outbox/<CUST>/intake-report.md`): date, customer code, per file id: kind, state,
   counts per class replaced, notes; totals; per token class the rules that fired and how often; Decisions (code or
   token, class, reason, count, file ids; `report.decisions`, at most `MAX_DECISIONS` rows; `Hit.reason` is set by
   `engine._reason`: the rule of a guessed name, a form of the register, the pattern of structured data); Kept as
   written (reason, rule, candidates; `report.kept_rows` over `Run.spared` and `Run.numbers_kept`); never a value. It
   is checked against the registered forms and the structured patterns only. Private (`<vault>/reports/<CUST>/
   <date>-<time>.md`, mode 600): original names, metadata, Replacements (registered and structured), Wiped (value,
   class, token, rule, count, positions), Learned forms (form, class, from which value), Candidates only for the
   stop of `--review`, dropped items and the reason, Kept as written (counts only).
   `intake.kept_counts(rec)` and `intake.kept_text(counts)` give the line `kept as written:` of `awb import`;
   `patterns.labelled_numbers(text)` counts the phone-shaped numbers a number label keeps.

`unknown_candidates(text, known, rules=wipe._ALL_RULES, keep=())` runs the rules of the first release (the goal
check of `awb spawn` passes `STRONG_RULES`); `rules=None` gives the values of `_collect(text, known, state=None) ->
list[WipeSpan]`, the rules of wipe mode. `wipe_text(text, p)` wipes one text without an import (the task-description
path of the web console). `wiped_text(counts)` is the one line of counts.

## `awb/check.py`

```python
def check_text(text: str, register_path: Path) -> list[dict]   # matcher.public(...) plus structured spans, positions in normalized text
def check_file(path: Path, register_path: Path) -> list[dict]
```
CLI `awb check FILE...` prints JSON lines `{"file":..,"start":..,"length":..,"cls":..}` and exits 1 on any hit.
It never prints the matched value or the code.

### One text screen (F1 step 3, 2026-10-15)

```python
SECRET_CLASSES = ("secret", "private-key", "token", "homepath")
WITHHELD = "[withheld]"
class Screened(NamedTuple): text: str | None; found: tuple[str, ...]
def screen(text: str, names, mask: bool = False, allow: tuple[str, ...] = ()) -> Screened
```
`screen` is the one text screen of the five doors that check a text before it leaves the machine or is shown.
`names` is a Matcher, a `LocalCheck` or a `RemoteCheck`; the door chooses where the names come from. Every door
gets the same classes: registered names and structured data (also behind base64 and hex blocks and under a bidi
override) and the gate's four detectors of `SECRET_CLASSES` (over the text as given, its normalised form and its
decoded blocks). `found` lists the classes, sorted, without those in `allow`. `text` is the normalised text; with
`mask` every hit is replaced by `[withheld]`, and `text` is None when a hit cannot be masked (a secret class, a hit
behind an encoding or under a bidi override, a hit that a second check of the masked text still finds). It raises
what the name check raises (`CheckUnavailable`, `RegisterError`) and never carries a value. A new detector goes
into `screen` and so reaches every door.

| Door | Where | Names from | Refuses | Masks | Passes |
|---|---|---|---|---|---|
| Ask question (`awb ask`, the form page) | `awb/tcp/ask.py` `screen` | none (B-089: no content check inside, `screen` is a no-op) | nothing | nothing | everything |
| Project chat (question, project files, tool answers, model answer) | `awb/tcp/web/chat_service.py` `screen` | none (B-089: `screen` only normalises) | nothing | nothing | everything |
| Working copy of an imported material | `awb/tcp/web/materials_api.py` `Store.checked` | register or check socket | every class | nothing | nothing |
| Project read API (goal, project files) | `awb/tcp/web/projects_api.py` `checked` | none (B-088: no content check inside; `checked` returns the text as written and `redacted` false) | nothing | nothing | everything |
| Owner status file and run summaries | `awb/tcp/owner.py` `name_check`, `summary_screen` | none (B-089: `name_check` answers `passed`, `summary_screen` lets every text pass) | nothing | nothing | everything |

Ask, the chat, the project read API and the owner status run no check (B-088 and B-089, the owner's word of 2026-11-25: the
checks stay at the entry and at the exit). The working copy of an imported material is the entry: it refuses when the name
check cannot run.

## `awb/gate.py`

```python
@dataclass
class Finding: file: str; line: int; cls: str    # cls: name | secret | private-key | token | homepath | blocklist | identifier

def scan_files(files: list[Path], register_path: Path | None) -> list[Finding]
    # name: via Matcher when a register exists (positions turned into line numbers)
    # secret: a key-like assignment (keyword ak/sk/secret/password/pass/pw/passphrase/token/api_key/access_key/
    #         private_key/auth/credentials, the German words, followed by : or =, also after a -- or -D flag,
    #         inside a longer value, as an XML element or key/value pair, or with the value on the next line)
    #         whose value is 16+ chars with entropy >= 3.5 bits per char and is not a placeholder or a reference;
    #         a password in a URL userinfo, after curl -u, in .pgpass, .netrc, a credential table, an
    #         Authorization header, a .htpasswd hash, a bare key pair within two lines
    # private-key: the armour line (also ---- BEGIN ... ----), a PuTTY key file, a JWK with "d", an age key,
    #         the base64 of a private key armour
    # token: known prefixes (GitHub gh[oprsu]_ github_pat_, GitLab, Slack xox*/xapp/webhook, Google, SendGrid,
    #         npm, PyPI, Hugging Face, Stripe, Telegram, Discord, Twilio, JWT, AKIA/ASIA/HPUA), a digit inside
    # homepath: the Linux, macOS and Windows home spellings, the super-user home, ~user/, a tar listing line,
    #         -home-<user>-
    # blocklist: what a line of the owner's local blocklist matches (gate.BLOCKLIST_FILES, AWB_BLOCKLIST for tests;
    #         one regular expression per line, flags in scoped form only)
    # identifier: a 32-hex id (also 0x), a UUID (also glued with a dash), a 5 or 6 digit number after 'tenant',
    #         'domain', 'project', 'account' or 'Mandant'
    # every detector runs over the text, its normalised form and what its base64 and hex blocks decode to
def staged_files(repo: Path) -> list[Path]
def scan_message(path: Path, matcher) -> list[Finding]   # a commit message file, label "commit message"
def selftest(register_path: Path | None) -> list[str]   # plants one case per class in a temp folder, expects exactly that class,
                                                       # then a clean file expects nothing, then a commit message; returns failures
```
CLI `awb gate [--staged] [--pushed [--remote NAME]] [--message FILE] [--inside] [--exit] [--selftest] [PATH...]`:
prints `cls  file:line` per finding, exit 1 on findings. B-087: the gate checks content at the exit only. `--pushed`
(and `--message FILE --exit`, `awb pr take`) is the exit check: the classes name, secret, private-key, token, homepath
and blocklist (and opaque, attribution, too-large); `EXIT_FREE` (identifier) is never reported. `--staged` and
`--message` inside run no content check: a project folder (`in_project`) or `--inside` report `INSIDE_KEPT` only
(attribution, owner-date, too-large) and need no register; `scan_message(path, matcher, inside=False)`,
`_scan_staged(repo, matcher, inside=False)` and `scan_commits(repo, commits, matcher, inside=False)` take the same
flag (the deploy and the runner's check 6 call it inside). `ask_repo` and `ASK_CLASSES` are gone: an ask project is a
project. `hooks/pre-commit` and `hooks/commit-msg` (executable, sh, `--inside`) refuse a commit of this repository only
for `INSIDE_KEPT`, `hooks/pre-push` runs the exit check; `hooks-build/` passes `--inside --no-register`;
`install_hook` writes the three git hooks of another repository (a project is inside by itself).
`rules/allow-domains.txt`, `rules/stop-words.txt` are data files read by patterns and intake.

## `awb/projects.py`

```python
PROJECT_KINDS = ("engagement", "lab", "topic", "code")
@dataclass
class Project: code: str; kind: str; customer: str; platform: str; path: str; memory_key: str; state: str; created: str
def load(p: config.Paths) -> list[Project]      # projects.tsv, strict like the register, header fixed
def spawn(p: config.Paths, kind: str, goal: str, customer: str | None, register_path: Path, tags: list[str] = ()) -> Project
    # refuses: unknown kind; customer given but not a CUST code in the register; goal or tags with a name hit
    #   (check.check_text) or with a blocklist hit; a folder that already exists.
    # creates <projects_root>/<tcp-code>/ with SCOPE.md (code, kind, customer code or none, tags, goal, created,
    #   mode sealed), STATE.md (empty state template), OPEN.md, RESOURCES.md, input/, evidence/,
    #   deliverables/, reviews/, a CLAUDE.md of at most 30 lines pointing at the Workbench rules,
    #   `git init`, first commit; registers the project (memory_key = the absolute path with '/' -> '-').
def close(p: config.Paths, code: str) -> Project   # state -> closed (archive later)
```
CLI `awb spawn KIND --goal TEXT [--customer CODE] [--tag T]...`, `awb projects list`.

## `awb/cli.py`

`awb init`, `awb intake [--customer CODE|new] [--review] FILE...`, `awb register add CODE KIND FORM...` (several
forms in one write; `-` reads them from standard input; then `backscan.report(new, p)` prints where the new forms already
stand, `awb/backscan.py`: `scan(entries, p, limit=None) -> Result(hits, unread, closed, read, binary)`, the exit code never
changes), `awb register find WORD...` (the code and the kind of the
entry whose form is these words or `no code`; the owner's terminal only, refused in a pipe, as the work user and in an
assistant session),
`awb register new CUST|PART` (prints a fresh code; PERS, ORG and SITE are refused with a line that names `--review`),
`awb register list` (codes, kinds, counts of forms; the forms themselves only with `--forms`, this is the vault side),
`awb register retire CODE`, `awb check`, `awb gate`, `awb spawn`, `awb projects list`, `awb import` and `awb words`
(delegated). Exit codes: 0 ok, 1 findings or a file withheld, 2 usage or error.

## Additions after the review of 2026-09-22

- `Extraction.scan_text`: raw text that is checked for names only. `awb.extract` adds `INCOMPLETE`,
  `is_incomplete()`, `temp_root()`, `make_temp_dir()`. `office.extract_office(path, kind, depth=0)`.
- `normalize` also decodes RFC 2047 words, JSON and RTF escapes, quoted-printable runs and double percent encoding,
  and removes every default-ignorable code point. `Normalized.to_original_end` maps the end of each character.
- `matcher.fold_text`; the matcher finds forms spread out by any separators, look-alike letters and case changes.
  `Matcher.replace` raises on overlapping spans.
- `register.next_sub_code(entries, parent, kind)`.
- `intake.unknown_candidates(text, known, rules=...)`, `intake.STRONG_RULES` (used by spawn), `report.render_minimal`.
- `check`: a path that carries a form is printed as `file N`; class `path`; `--no-register`.
- `gate`: printed paths are masked; `--no-register`, `--register`, `--repo`; `GateError`, `DETECTORS`, `CLASSES`;
  class `opaque` for files it cannot read; a PDF is read through pdftotext (`gate.pdf_text`) and checked as text,
  opaque when that fails or it has no text layer. The gate fails closed when no register can be loaded.
- `cli.SafeParser` never echoes an argument. `projects.spawn` refuses without a register and refuses a goal that
  looks like it carries an unregistered name.

# Release 2 (decided 2026-09-22): seal, vault encryption, client hooks, knowledge base, ledger, career, writing checker, review

Same ground rules as above. Each module has `main(argv) -> int` and parses its options with `cli.SafeParser`; the
command line reaches it through `cli.DELEGATED` (already wired). Exit codes 0 ok, 1 findings or blocked, 2 error.
Unix socket paths may not exceed 100 characters: tests put sockets under a short folder from
`tempfile.mkdtemp(prefix="awb", dir="/tmp")`, never under pytest's `tmp_path`.

## The seal (his decision: a new system user without sudo on this host)

Two users. The owner (the user who runs `sudo`, `$SUDO_USER`) keeps the vault (`<owner-home>/tcp-vault`, owner
home 750, the work user is not in its group). The work user `awb` (no sudo, not in the groups ubuntu, docker, adm, sudo, lxd) runs every working session.
Its home `<work-home>` holds `tcp-shared/`, `tcp-kb/` and the projects `tcp-<code>/`. The owner is in group `awb` so
that the intake can write the outbox (`tcp-shared/outbox`, mode 2770, group awb). Code for the work user is installed
read-only to `/opt/tcp-awb` (root-owned, own venv, `/usr/local/bin/awb` points at it). Paths come from
`/etc/awb/paths.conf` (see `awb/config.py`).

Since SB1 of the self-build (`presentations/self-build`, 2026-10-11) a build user `awb-build` (system user, its own
group alone, no password, home `/srv/awb-build/home`) and its folder `/srv/awb-build` (a 20 GB loop image) exist
beside them; `seal/README.md`, section "The build side", lists the folders, owners and modes. `/etc/awb` is root:awb
751, `paths.conf` and `blocklist.txt` 640 root:awb; the host file gains `build_user` and `build_root`.
`awb/config.py`: `BUILD_ROOT = "/srv/awb-build"`, `build_user() -> str | None` and `build_root() -> Path` (from the
root host file, else `BUILD_ROOT`), `is_build_user() -> bool` (never root; by `build_user` of a readable host file,
else, when the host file is closed to the uid, by a passwd home inside `BUILD_ROOT`). `awb/hooks.py`:
`build_guard(data, root=None, home=None, tmp=None) -> str | None` with the classes `NO_CLONE`, `ANOTHER_CLONE`,
`BUILD_VENV`, `OUTSIDE_BUILD`; `build_place_class(path, own, root, write=False, tmp=None)`; `build_selftest() ->
list[str]` (part of `selftest()`); `BUILD_HOOKS = ("pre-tool", "pre-write", "post-write")`, the other hooks exit 0
for the build user; `hook_post_write(data, names=True)`. `awb/gate.py`: `blocklist_files()` is the selftest's own
list alone for the build user. `awb/build.py`: `awb build serve`, the runner since SB3 (`awb/buildrun.py`).

Since SB2 `awb/build.py` holds the queue and the records; `serve`, `selftest` and the hidden `unit` call
`awb/buildrun.py` (SB3). The queue:
`queue_dir() -> Path` (`AWB_BUILD_QUEUE`, else `~/tcp-awb/build/queue`), `QUEUE_FILE = "QUEUE.md"`,
`parse(text, qdir=None) -> (list[Task], list[Note])`, `read_queue(qdir=None)`, `Task` (frozen: `id`, `title`, `line`,
`model`, `effort`, `depends`, `paths`, `tests_replaced`, `check`, `budget`, `clock`, `prompt`; `prompt_name`,
`block()`), `Note(id, line, kind, reason)` with `kind` "refused" or "incomplete" and `text()`, `ID_RE`, `KEYS`,
`DEFAULTS`, `ALWAYS_ALLOWED`, `reserving(paths)` (the paths that reserve a path in the pick and in `list_lines`:
all but `ALWAYS_ALLOWED`). The prompt: `HEADER`, `compose(task, prompt) -> str`, `read_prompt(task, qdir=None,
register=None, names=True) -> str` (raises `PromptHeld`, the state `held: prompt`; `register` and `names` are
ignored: no content check, B-087; `scan` is gone, `add` and `cmd_answer` check no content either). The records: `runs_dir() -> Path` (`AWB_BUILD_RUNS`, else `<build_root>/runs`), `RUN_FILES`,
`COMMAND_FILES` (`answer.txt`, `widen.txt`, `widen.log`, `stop-wanted`, `reported`), `STOP_FILE`, `STATES`, `OPEN_STATES`,
`STATE_RE`, `Run(id, n, folder, state, since)`, `read_state(folder)`, `write_state(folder, state, now=None)` (one
line `<state>\t<time>`, written atomically), `runs_of(id)`, `latest(id)`, `new_run(id, runs=None, state="queued")`,
`task_lock(id)` (flock of `runs/<ID>/.lock`, which the runner takes too). The lines: `line(run)` (the one-line forms of
DESIGN.md section 6), `list_lines()`, `board_line()`, `deploy_tail()` (SB4: live, main, not deployed through `buildrun.deployed_info`), `ended_lines()` (marks each run `reported` with the state it
printed). The commands: `add(path, qdir=None, runs=None, register=None) -> Task` (raises `Refused`),
`cmd_show`, `cmd_answer`, `cmd_retry`, `cmd_widen(tid, paths, runs=None, tests_replaced=None)` (A5: the ids go into
the `tests_replaced` of the run's `task.md`, the snapshot `Runner._ctx` reads; a line per widen in `widen.log`),
`cmd_stop`, `main(argv)`.

`awb/buildrun.py` (SB3), the runner. Since F1 step 6 it keeps the runner (`Runner`, the records, the board's
state, the nudge, `check_main`, `serve_main`) and its parts are `awb/build_units.py` (`Host`, `build_root`, the
run's `Ctx`, the units, `_hidden`, `model_allow`, `name_binds`, the board files), `awb/build_unit_side.py` (what
runs in the units as the build user: `unit_main`, `unit_allowed`, `outcomes`, `failed_nodes`),
`awb/build_checks.py` (checks 1 to 11, `git`, `unit_run`, the checks of `awb build check`), `awb/build_probe.py`
(`awb build probe`), `awb/build_risk.py` (not joined into `buildrun`: `RULES`, `assess(host, a, b) -> Risk`, `ask`, `note`
at the end of a run, `line_of(folder)`, `month_lines`) and `awb/build_selftest.py` (`World`, `SELFTEST_CASES`, `selftest`). Every name below still
answers as `buildrun.NAME` (`awb/parts.py`: `parts.join(name, *parts)` copies the names of the parts into the old
module and hands a name set on it on to the part that holds the same object; the selftest, which imports the
runner, is loaded on the first use of one of its names). `Host` (every place and stand-in: `root`, `runs`, `queue`, `units`, `board`,
`deployed`, `model_key`, `model` (`login` or `key`, from `build_model`), `register`, `build_uid`, `git_run`, `wall`, `now`, `sleep`, `minute`, `poll`, `tick`,
`suite_seconds`, `retry_wait`, `push`, `push_url`, `mail`, `precheck`, `resolve`, `python`, `hooks_path`, `client`,
`awb`, `quiet`, `risk_model` (`build_risk_model = on`); `Host.from_config()`), `build_root()` (`AWB_BUILD_ROOT`, which the tests set, else
`config.build_root()`). The units: `Spec(name, argv, seconds, cwd, home, rw, hidden, binds, allow, netns,
env, stdin, stdout, stderr)` (`netns`: `PrivateNetwork=yes`; the suite unit has it with `SUITE_ALLOW`, loopback
alone), `Ended(result, code)`, `Units` with `start(spec)` (a handle with `poll() -> Ended | None`),
`attach(name)`, `result(name)`, `stop(name)`, `probe()`; `SystemdUnits(user, run, popen)` with `argv(spec)`, the one
fixed `sudo -n systemd-run` form; `sudo -n systemctl stop|reset-failed` of a name of `UNIT_RE` alone;
`LocalUnits(commands)` for the tests and the selftest. The helpers the units run as the build user:
`unit_main(args, fin, home, seconds)` (`prepare`, `rekey`, `handover`, `rebase`, `suite`, `clean`, `outdir` (the out
folder of a check); `prepare`, `rekey`
and `clean` take `login` as a last argument in the login mode, `prepare` and `rekey` exit 7 without a login),
`handin(key, bundle)`, `unit_allowed()`, `LOGIN_IN_HOME`, `LOGIN_COMMAND`, `LOGIN_HELD`. The owner's git, in `main.git` only: `git(host, *args)`, `rev`, `is_ancestor`,
`ensure_main`, `owner_identity`. The checks, each raising `Stop(state)` with its line in `ctx.lines`: `check_unit`,
`check_client`, `check_answer`, `check_commits`, `check_identity`, `check_gate`, `check_paths`, `check_books`,
`check_suite` (A7: when the first run of the whole suite has failures, the unit reran `failed_nodes(results)` (at
most `RERUN_MAX`) into `rerun.xml`; all passed is green with `note_flaky(host, ctx, nodes)`: the line `flaky: NODE...`,
`flaky.txt`, a row in `runs/FLAKY_LOG`, a line in `build/queue/FLAKY_FILE` the second time in `FLAKY_DAYS` days),
changed tests first: `changed_args(host, ctx)` names the changed paths to the suite unit as `CHANGED_ARG + PATH`, the unit runs
`first_files(tree, files, changed)` before every other file and writes `FIRST_FILE` (`first_verdict`), and
`note_first(host, ctx)` puts `first_line(obj)` into `first` of the run folder while the suite still runs
(`build.first_word(run)`, `build.first_red(run, mark)`, `build.FIRST_RE`); `lane_runs(tree, runs)` takes the
tests of `SUITE_LANE` out of the alone runs into their own pytest, with `LANE_SPARE` queue workers idle meanwhile;
`check_hollow`, `check_own`; `parse_result`, `outcomes(xml)`, `scan_commits`, `push_main(host,
register) -> "pushed" | "pending" | "refused"`. `Runner(host)` with `serve()`, `reconcile()`, `poll_once()`,
`pick(tasks)`, `start(task, run)` (returns the started session for `run_session`), `resume`, `judge`,
`judge_and_merge` (`onto_main(ctx)` first: when `main` moved since `ctx.start`, check 4 on the branch as the session
left it, then `rebase(ctx, main, when)` before the checks, `-> "rebased" | "conflict" | "failed"`; a conflict there
is `red: rebase conflict`, one after a green round stays `stale`), `publish`, `finish`. What he reads: `write_result`, `write_state_tsv`, `deployed_info`. The
selftest: `World(base, python, quiet=True, like=None)` (`like`: a world no task ran in, copied in place of a new
seed), `SELFTEST_CASES`, `SELFTEST_REQUIRED` (a case missing from the cases fails the
selftest), `selftest(only=None, python=None) -> list[str]`, `acquire_lock`, `snapshot_prompt`. F2 G1, a branch from
outside: `check_main(ref, host=None)` (`awb build check REF`, exit 0 `passed`, 1 another end, 2 refused),
`resolve_ref(host, ref)` (in `host.working`, else the current folder; `REF_RE`, no range), `fetch_ref(host, ctx,
commit)` (into `refs/quarantine/<C-ID>/1/head`), `check_branch_commits(host, ctx)` (check 4 of a branch),
`check_onto_main(host, ctx)` (when `main` moved past the merge base: `git merge-tree --write-tree` and one commit on
top of `main` in `refs/quarantine/<C-ID>/1/onto`, which the suite exports; a conflict is `red: rebase conflict`),
`check_outdir`, `check_task(cid)`, `check_protected(host, ctx, allowed)` (check 7 of a branch with `build.PROTECTED`
the other way round: `red: protected path` unless `awb build check REF --allow-protected` wrote `allow-protected`
into the run folder, R2), `Runner.check_branch(run)` and `Runner.judge_check(ctx)` (checks 4, 6, 7, 9 and 10,
with the runner's lock held; `poll_once` takes a queued check before the next task, `reconcile` ends a running one
`interrupted`); `awb/build.py` holds `CHECK_ID_RE`, `check_ids(runs)`, `new_check(runs)` and the state `passed`;
`state.tsv` carries a `check` row (id, state, time, short hash) for each of the `CHECKS_SHOWN` newest. SB5: every task unit
of `SystemdUnits.argv` names `FAILED_UNIT % name` in `OnFailure=` (not `PROBE_UNIT`); `failed_main(unit)` (`awb
build failed`, the oneshot's command) with `runner_alive(runs)` and `record_failed(host, name, result) -> "watched" |
"written" | "not written"` (a `failed` row of `state.tsv`, at most `FAILED_ROWS`); A6: `nudge_main()` (`awb build nudge`) and
`nudge(host) -> [line]`, `nudge_due(host, run)`, `nudge_commands(tid, state)` and `nudged_rows(runs)` (the mark
`NUDGE_FILE` of a run folder, `NUDGE_MINUTES`, a `nudged` row of `state.tsv` with id, state and the time of the mail); `board_write(board, name,
data)` and `board_read(board, name)` (the board's folder, no link followed); the probe: `probe_lines(model)`,
`probe_spec(host, argv, allow, stdout=None, binds=None)`, `run_probe(host, user) -> [(key, passed, line)]` (the
checks `loopback`, `stub` and `host` refuse port 22 of the host itself, `probe_target(key)`, `host_address()`); the
task unit's resolver: `resolvers()` (the upstream nameservers of `UPSTREAM_RESOLV`), `on_host(addr)`,
`addresses(name)`, `model_allow(host) -> (allow, {name: addresses})` (no nameserver in `allow`, B4) and
`name_binds(folder, names) -> [(hosts, "/etc/hosts"), (resolv.conf, "/etc/resolv.conf")]`, `write_probe`, `read_probe`,
`probe_check(board) -> (passed, what, note)` for `awb seal check`, `probe_main()`.

The board's reader of `state.tsv` (SB4) is `awb/tcp/board.py`: `build_state(p) -> dict | None` (every cell matched:
ids by `_ID`, state words in `BUILD_WORDS` with a reason only from `BUILD_REASONS`, queue holds from `QUEUE_HELD`,
short hashes, times; SB5: `failed` rows by `_TASK_UNIT`, `UNIT_RESULTS` and the time; `check` rows by `_CHECK_ID`),
`build_line(p) -> str`;
`awb board` and `projects_api.board()` (the field `build` of GET /api/board) print it.

### `awb/vault.py`: encryption, the daemon, the client

Encryption with gpg symmetric AES256 through subprocess, always with `--batch --pinentry-mode loopback
--no-symkey-cache --homedir <vault>/.gnupg` (a private homedir, mode 700). The passphrase goes through its own pipe
(`--passphrase-fd N`, `pass_fds`), data through stdin and stdout. Never a plaintext temporary file. Functions:

```python
def encrypt_bytes(data: bytes, passphrase: str, homedir: Path) -> bytes
def decrypt_bytes(data: bytes, passphrase: str, homedir: Path) -> bytes   # raises VaultError("wrong passphrase or damaged file")
class VaultError(Exception): ...          # messages carry no value
class VaultLocked(VaultError): ...
class VaultUnavailable(VaultError): ...   # no daemon, socket missing, refused, timeout
class VaultBusy(VaultError): ...          # "busy": a reload hands the daemon over, try again (T2)
```

Daemon `awb vault serve` (run by systemd as the owner; in tests in a thread with short socket paths):

- Two unix sockets. Admin socket `Paths.admin_sock` (mode 600, owner only). Check socket `Paths.check_socket`
  (mode 660, group of the daemon process, folder created if missing). Protocol: one JSON object per line, one
  answer per request, requests up to 4 MB, 10 s read timeout per connection.
- States: `plain` (register.tsv exists unencrypted, no .gpg: works without unlock), `locked` (register.tsv.gpg
  exists, no passphrase in memory), `unlocked`. Status never reveals counts of forms to the check socket.
- Check socket ops: `{"op":"check","text":S}` answers `{"ok":true,"hits":[{"start":..,"length":..,"cls":..}]}` using
  the same logic as `check.check_text` (normalize, matcher over the register, structured patterns), positions in the
  normalized text; never a code, never a form. `{"op":"ping"}` answers `{"ok":true,"state":"plain|locked|unlocked"}`.
  When locked: `{"ok":false,"error":"locked"}`. Rate limit 600 requests per minute per peer uid, then
  `{"ok":false,"error":"rate"}`. Every check call is logged to `<vault>/log/checks-YYYY-MM.tsv` (time, peer uid from
  SO_PEERCRED, text length, hit count). Never the text.
- Admin socket ops (owner only): `unlock` (passphrase; verified by decrypting the register), `lock` (drops the
  passphrase and the register from memory), `status` (state, count of codes and forms), `register_load` (returns the
  register text), `register_save` (text; the daemon validates it with `register` rules, encrypts and writes it
  atomically, reloads its matcher), `seal_file` (path of a plaintext file inside the vault: writes `<path>.gpg`,
  overwrites and removes the plaintext), `open_file` (path of a `.gpg` in the vault: returns its content base64).
  Since T2: `reload` (the hand-over below); `ping` on the admin socket and `status` also answer `ops` (the admin op
  names) and `release` (the real path of the tree the package came from), `status` its `pid`.
- The reload (T2, 2026-10-07): `admin_call("reload", timeout=RELOAD_CLIENT_TIMEOUT)` (75 s). The daemon decides within
  `HANDOVER_DEADLINE` (45 s): it takes `vault_lock` (an intake in flight delays it), sets `handing_over`, copies its
  state under its lock, starts `_takeover_command(fd)` (`python -I -m awb vault serve --takeover FD`) with the socket
  pair and both listening sockets passed, writes one line (`state`, `passphrase` when unlocked, `since`, the two
  descriptors and paths), waits for `{"ok","pid","release"}`, pauses its accept loops, writes `go`, waits for
  `{"serving":true}`, sends `MAINPID=<child>` to `$NOTIFY_SOCKET`, closes the pair (the child then sends `READY=1`)
  and answers `{"ok":true,"state","pid","release"}`; it leaves through `Daemon.leave()` (socket files kept, requests
  in flight answered, passphrase forgotten). On any failure the child is killed and waited for, the daemon keeps
  serving and answers `{"ok":false,"error":"failed","detail":"the new daemon did not come up (<word>)"}`. During a
  hand-over `unlock`, `lock`, `register_save` and `seal_file` answer `busy`; `ping`, `status`, `check`,
  `register_load` and `open_file` answer as always. `vault.hand_over(owner, command, fds, line, deadline, check)` is
  the parent's side for both daemons; `sd_notify(msg)`, `no_dump()` (`PR_SET_DUMPABLE` 0 at every daemon start),
  `release_path()`. `ping(sock, timeout=10.0)` and `check_remote(text, sock, timeout=None)` take a timeout.
- `awb vault unlock` reads the passphrase with getpass (or from stdin with `--stdin`), sends it to the admin socket.
  `awb vault lock`, `awb vault status`. `awb vault encrypt` (one time): asks for a new passphrase twice, encrypts
  register.tsv, keep.tsv, every file under originals/ and reports/, removes the plaintext (overwrite then unlink),
  then tells the daemon to unlock with it.

Client `vault.check_remote(text: str, sock: Path) -> list[dict]` raises `VaultLocked` or `VaultUnavailable`.

Since F1 step 7 the client is `awb/vault_client.py` (the errors, `since_or_none`, `SINCE_FORMAT`, `check_remote`,
`ping`, `ping_state`, `locked_line`, `admin_call` and the limits of the wire) and the sockets of a daemon with the
hand-over are `awb/handover.py` (`_bind`, `_adopt`, `_inherited`, `_peer_uid`, `_Pair`, `hand_over`, `sd_notify`,
`no_dump`, `release_path`, `HANDOVER_DEADLINE`, `RELOAD_CLIENT_TIMEOUT`). `check.py` and `register.py` import the
client alone, the key service the hand-over alone. `awb/vault.py` keeps the encryption, the daemon and the commands
and is the door to both (`awb/parts.py`): every name still answers as `vault.NAME` and a name set there reaches the
part that holds it.

Integration (change these existing modules, keep every existing test green):

- `check.check_text(text, register_path)`: if the register file is readable, work locally as now; else if
  `register_path` is None or unreadable, use `check_remote` with `config.paths().check_socket`; if that raises,
  raise `check.CheckUnavailable` (fail closed). `awb check` and `awb gate` exit 2 with "name check unavailable: vault
  locked" or "...: no vault daemon" and never report clean in that case.
- `register.load(path)`: when `path` does not exist but `path.with_suffix(".tsv.gpg")` does, load through the admin
  socket (`register_load`). `register.save` likewise through `register_save`. The intake and `awb register` then work
  unchanged for the owner while the vault is encrypted.
- `intake`: originals and private reports are sealed (`seal_file`) after writing when the vault is encrypted.

### `seal/`: setup and verification (bash, run by the owner with sudo, idempotent)

- `seal/setup.sh [--dry-run] [--mirrors]`: everything described above: user and group, home modes, the owner in
  group awb, move `<owner-home>/tcp-shared` to `<work-home>/tcp-shared` if it exists, create `<work-home>/tcp-kb` (git
  init), install `/opt/tcp-awb` from the repository (since T1: `git archive HEAD` into `releases/<commit>`, venv with
  system site packages, one `.pth` line, the exchange of `src`; see "The deploy" at the end), `/usr/local/bin/awb`,
  write `/etc/awb/paths.conf`, install and start every `seal/*.service` (the vault daemon: User=<owner>, Group=awb,
  RuntimeDirectory=awb, RuntimeDirectoryMode=0750), copy the
  owner's `~/.ssh/authorized_keys` to `/etc/ssh/authorized_keys/awb` (root, 644) with an sshd drop-in that points the
  work user alone at it (checked with `sshd -t` before the reload), turn the work user's two crontab jobs into root
  owned timers that run as the work user (`seal/work-jobs/`), name the work user in `/etc/cron.deny` and remove its
  crontab (F2 G3), install `seal/work-claude/settings.json` and
  `seal/work-claude/CLAUDE.md` into `<work-home>/.claude/`. Home folders are read with `getent passwd`, never
  written into the script. `--mirrors` adds read-only bind mounts of the public doc
  mirrors under `/srv/tcp-mirrors/` with fstab entries. `--dry-run` prints every command and changes nothing, and
  works without root. Refuses to run when a step would touch the owner's vault or password store.
- `seal/verify.sh` (sudo): as the work user each of these must fail: read the register (plain or .gpg), list the
  vault, read the owner's password store, `.claude`, `.ssh`, any folder in the owner's home, `sudo -n true`; the work user is
  in none of the groups above; the check socket answers ping; the work user can write `tcp-shared`; the owner can
  write the outbox; the work user's ssh key file is root owned and not writable for it, `sshd -T -C user=awb` names
  that file, `crontab -l` as the work user is refused and both timers of its nightly jobs are enabled. Prints PASS or
  FAIL per line, exit 1 on any FAIL.
- `seal/work-claude/settings.json`: hooks of the next section with absolute `/usr/local/bin/awb`, permissions deny
  for `mcp__*` (connectors of the account hand raw customer text to a session, T-101), no other change.
- `seal/work-claude/CLAUDE.md`: at most 60 lines: codes only, never repeat a name he types, intake is his, where
  things are, the ledger and career commands, the writing rules in short, English note rule.
- `seal/setup.sh` (and `--update`) adds `step_build` after `step_managed`: the build user, the image
  (`/var/lib/awb-build.img`, made once when `/` keeps 10 GB after it, `FSTAB` line with `loop,nofail,nodev,nosuid,
  noatime`), the folders on it only when it is mounted, `suite_venv /srv/awb-build/venv`, the immutable home template
  (`seal/build-claude/settings.json`, `CLAUDE.md`, the owner's identity), `/opt/claude-build` (pinned by
  `BUILD_CLIENT_VERSION` and `BUILD_CLIENT_SHA256`). Units in `INSTALL_ONLY` (`awb-buildd.service`) are written and
  not enabled. `seal/verify.sh` adds the build checks and the probes as `awb-build`, in a transient unit with the
  task's properties.
- `awb/seal.py`: `awb seal check` runs the parts of verify.sh that need no root (for the current user) and prints PASS
  or FAIL. On a host whose host file carries an `egress` line it also checks that the egress filter is loaded,
  refreshed within 15 minutes and in that mode, from `/var/lib/awb-egress/status.json`. On a host with a build user
  it runs `buildrun.selftest()` and `buildrun.probe_check()` of `tcp-shared/build/probe.tsv` (SB5).
- `awb/egress.py` with `seal/egress/work-egress.nft` and `seal/egress/ALLOW.md`: the egress filter of the work user
  (an nftables table by uid; `awb egress status|load|enforce|count`). `seal/verify.sh` checks it is loaded in the
  mode of the host file, takes the work user's uid alone, accepts an established packet only with the mark of the allow rules, counts a planted connection of the work user and leaves one
  of the owner's uid uncounted. Tests: `bash -n` on every script, `setup.sh --dry-run` output contains each required step and no command
  touches the owner's vault or password store except to set their modes.

## `awb/hooks.py`: client hooks for working sessions

`awb hook NAME` reads the hook JSON from stdin. Messages never carry a name or a code of the register.

Since F1 step 6 the pre-tool guards of both users are `awb/toolguard.py` (`guard`, `place_class`, `build_guard`,
`build_place_class`, their classes, `hook_pre_tool`, `hook_build_tool`, `refusals` and `selftest`; also the exit
codes `OK`, `ERROR`, `BLOCK`, `project_root` and `_sealed`, which the guard needs) and the receipt of a sealed start is
`awb/receipt.py` (`receipt`, `GUARDS`, `_start_receipt`, `refused_today`, `refused_line`, `keys_call`).
`awb/hooks.py` keeps the hooks and `main` and is the door to both (`awb/parts.py`): every name still answers as
`hooks.NAME` and a name set there reaches the part that holds it.

Since F1 step 7 the four project-root finders walk through one function, `config.scope_root(start, *, depth=None,
strict=False) -> Path | None` (the nearest folder at or above `start` with a SCOPE.md). Each keeps its own edges:
`project_root` of the hooks reads at most 40 folders and answers None on a folder it cannot read;
`review.find_project` answers the start without a SCOPE.md; `pricebook.find_project` resolves links first; the
translate prompt starts at the folder of the file. `review` and `pricebook` raise on a folder they cannot read.

- `prompt` (UserPromptSubmit): DMZ 2, no name check and no structured-data check on typed text, a paste, the
  result of a background agent or a CI event. The one refusal is `_entry_key_hits(text)`: a private key block
  (`gate._PRIVATE_KEY_RE`) or an access key pair (`gate._detect_keypair`, also as `ak=... sk=...`), exit 2 with the
  class only (`private-key`, `access-key`), for an event with the agent id. A check that cannot run finds nothing
  and never refuses, so a locked vault never blocks typing.
- `pre-write` (PreToolUse on Write|Edit|MultiEdit|NotebookEdit, added 2026-09-24): exit 2 when the target lies
  inside the knowledge base (relative paths, `~` and variables, links and hard links resolved): facts go in
  through `awb kb add`, `amend` and `retire` only. A tool input the hook cannot read (not an object, a path with
  a NUL byte) blocks too.
- `post-write` (PostToolUse on Write|Edit|MultiEdit|NotebookEdit): for files under a folder named `deliverables`
  at any depth (whatever its case, also through a link) run `writing.check_file` (blocking tells only). A hit: exit
  2 with class and line numbers. Also exit 2 for a bidi override and a file over `MAX_WRITE_BYTES` (4 MB;
  `MAX_DELIVERABLE_BYTES`, 1 MB, under deliverables), which is not read at all. Inside a project (DMZ 2) there is no
  name check, no secret check and no mask: the file stays as written. Outside a project folder the name check and
  the secret refusal stay.
- `stop` (Stop): when `review.status(project)` lists a deliverable without a valid record, exit 2 with "run the
  review for: <file names made of codes>"; when `stop_hook_active` is true in the input, exit 0 (no loop).
- `session-start` (SessionStart): print JSON with `additionalContext`: the project's SCOPE.md, the first 60 lines of
  STATE.md, OPEN.md, counts of expired knowledge entries, days since the last career update when over 90. A
  section is shown as written (DMZ 2) and withheld on a bidi override only; a section cut at `SECTION_CHARS` is cut
  at a line end. The project folder's name and the reason a project is parked are shown as written.
- `hooks._emit(event, context, notice=None, root=None, brief=None)` prints no answer over `INLINE_LIMIT` (2000)
  bytes: a longer one keeps the first lines of `brief` (or of `context`) and ends with `NOTE_CUT`, which names
  `.claude/hook-notes/<hook>.md` of the project `root` with the whole context (`NOTE_LOST` without a project).
- Every hook stops itself after `HOOK_BUDGET` seconds (50, under the client's own 60) and fails closed: exit 2 for
  prompt, pre-write, pre-tool and post-write, a warning in the context for session-start.
- pre-tool (PreToolUse, matcher `Read|Edit|MultiEdit|NotebookEdit|Write|Glob|Grep|Bash`): `hooks.guard(data, p,
  home, sealed) -> str | None` is the class of a refused place (`ANOTHER_PROJECT`, `CLIENT_FOLDER`, `KEY_FOLDER`,
  `UNKNOWN_PROJECT`) or None (the PATH of `awb cloud call METHOD SERVICE PATH` and a `--param K=V` of `awb lab run`
  are API paths, read as text, T7); a refusal is one line on stderr and one line in `<shared>/sessions/guard.log`;
  `hooks.refusals(p, code, day)` counts them, `questions.record_refusals` writes `<shared>/english/refused.tsv`
  from the stop hook; `hooks.selftest() -> list[str]` and `awb hook selftest`.
- `projects.spawn` writes `<project>/.claude/settings.json` with these seven hooks, using `sys.executable -m awb hook
  NAME` as the command, so projects get them before the seal exists.

## `awb/kb.py`: the knowledge base (T-30 to T-36)

Folder `Paths.kb` (a git repository). One file per fact: `entries/KB-XXXX.md` with a header of `key: value` lines,
a line `---`, then the statement. Keys: id, scope (tcp|hcs), tags (comma list from `rules/tags.txt`), grade
(live|contract|docs|said|assumed), checked (ISO date), class (availability 30 days | api 180 days | stable 365 days),
expires (computed), source, tried (for a negative, `;`-separated, at least two), retired (ISO date, only when the
entry was withdrawn), why (one line, only then). `INDEX.md` is generated.

- `awb kb add --scope S --tag T... --grade G --class C --source TEXT [--tried TEXT]... [--force-new] STATEMENT|-`
  refuses: no English (Cyrillic letters, or more than 15 % German function words), a price (a number with EUR, € or
  "per hour"), a negative statement ("cannot", "not supported", "does not
  exist", "no ... available", "not possible", "unavailable") without two `--tried`, an unknown tag. Shows the three
  most similar entries (word overlap) and refuses above 0.6 unless `--force-new`. No name, structured data, code or
  secret check runs (B-089, the knowledge base is inside): a fact is written and shown as written, and needs no register.
  One exception for the scope tcp (decision A of 2026-12-22): `add` and `amend` refuse the name of a resource of a tenant
  (`kb.resource_name_problems`) in the statement, the source or a tried text; the message names the field, never the name.
  The exit is `kb.exit_screen` (run by `kb.export`, so by `awb kb export` and the dataset build): a fact with a registered
  name, a secret, a private key, a token, a home path, a blocklist word, a code (also inside a longer token) or the name of
  a resource of a tenant is left out and counted; an identifier, an address, a host name and a URL are never findings.
  `kb.exit_reasons(entries) -> (shown, {id: reason})` gives the reason per fact; `export` counts `resource name` apart
  from `withheld`.
- `awb/labnames.py`: the names of the resources of our tenants, `<shared>/tenants/resource-names.jsonl` (one row per name:
  name, tenant, project, first). `note_call` and `note` add the names of each call the lab client logs and never fail the
  call; `awb lab names collect [CODE...]` reads every run log and RESOURCES.md and prints counts only. `load(p) -> Names`,
  `Names.count(text)`, `problems(fields, names, hint)`. `rules/platform-names.txt` holds what TCP itself names (`name GLOB`,
  `regex RX`, `part WORD`). `LabNamesError` when the list cannot be read: every check then refuses.
- `awb kb amend [--checked D] [--force-new] ID STATEMENT|-` replaces the statement of an entry and keeps its id,
  its scope, its tags, its grade, its class, its source and its tried texts. Every check of `add` runs again, a
  negative against the tried texts the entry carries, and the entry itself is left out of the similarity check.
  `checked` moves only when it is given, `expires` follows it.
- `awb kb retire --why TEXT ID` withdraws an entry: the file, its history and its id stay, `find`, `scope`,
  `expired` and INDEX.md stop offering it, `show` still prints it with the date and the reason. The reason goes
  through the text checks of a statement. A retired entry is never compared for near duplicates, so the corrected
  fact can be added, and it cannot be retired or amended again.
- `awb kb find WORDS...` ranked by word overlap, with grade, checked and an EXPIRED flag. `awb kb show ID`.
- `awb kb scope TAG`: a Markdown briefing: facts by grade, negatives with what was tried, expired entries.
- `awb kb expired`: entries past `expires`.
- `rules/tags.txt`: the controlled tag list (ecs, evs, obs, vpc, elb, nat, dns, rds, rds-mssql, dcs, cce, cci, swr,
  iam, kms, cbr, csbs, waf, cfw, dc, er, vpn, eip, ims, bms, deh, gpu, modelarts, llm-gateway, terraform, api,
  pricing, ms-licensing, vdi, windows, linux, backup, dr, migration, network, security, monitoring, logging, sap,
  hcs-general, other).

## `awb/ledger.py` and `awb/career.py` (T-40 to T-46)

Ledger: `<shared>/ledger/YYYY-Www.jsonl`, appended under an exclusive `fcntl` lock. Fields: date, project (tcp code
or "none"), customer (CUST code or "none"), partner (PART code or "none"), tags (from `rules/tags.txt`), kind (proof,
inquiry, pricing, tender, training, tooling, code, other), done, outcome, deliverables (list), open (list). A request
item (`awb ledger request`) carries five more: request (true), inside (the host project code or "none"), start and
end (German time to the minute with the offset, `ledger.stamp`) and minutes (end minus start); its project, customer
and partner are "none".

- `awb ledger add --kind K --done TEXT [--project C] [--customer C] [--partner C] [--tag T]... [--outcome TEXT]
  [--deliverable P]... [--open TEXT]... [--date D]`: the texts are one line each and kept as written (B-088: no name,
  structured data or secret check inside; a control character is refused); codes must have the right shape.
- `awb ledger list [--from D] [--to D]`.
- `awb ledger request --done TEXT (--started HH:MM | --start-words TEXT | --minutes N) [--ended HH:MM] [--inside C]
  [--tag T]... [--kind K] [--outcome TEXT] [--deliverable P]... [--date D]`: one request item, a side task done
  inside a project session, a plain description without a code; `ledger.session_start(words, root, home)` takes the
  start from the newest transcript of the project (`lessons.transcripts`), `ledger.at(hhmm, day)` makes a German time.
  `awb ledger fix-request [--started HH:MM] [--ended HH:MM] [--minutes N] [--inside C]`:
  `ledger.fix_request(started, ended, minutes, inside, p)` rewrites the newest request line of this week or the
  week before in place under the lock of its week file. The career feed (`awb career feed`) makes each request a
  record of its own with its minutes.
- `awb report --by customer|tech|kind|project [--from D] [--to D] [--format md|html]`: Markdown (or a small HTML
  table page) grouped by the key, newest first inside a group, codes only. Written in plain style: no em-dash, no
  comma before "and" or "or".

Career: `<shared>/career.jsonl`. `awb career add --title --role --stack --outcome --cv-line`: the texts are kept as written (B-088: no
content check inside; the candidates of the ledger show a code as "a customer" or "a project"). `awb career update [--since D]`: a Markdown
draft with CV bullets grouped by theme (tags) and one LinkedIn paragraph, then `writing.check_text` over it; the date
of the run is stored in `<shared>/career-updated`. `awb career due`: days since the last update, exit 1 when over 90.
`awb career feed [--since DATE] [--out FILE] [--dry-run]` (B-115): `<shared>/career-feed/cv-evidence-DATE.md` (or
FILE) and `<shared>/career-state.json` (`ids`: item to `ev-NNN`, `records`: id to status and numbers with their
method, `day`, `next`); `career.feed(p, since, out, day, repo, dry) -> Feed` (`path` None and nothing written when
`dry`; `counts`: records, usable, empty sectors, verify ask), `FeedStopped` (a `CareerError`, exit 1) when
`exit_check` finds something, `scrub(text)`, `internal_words(text)`, `internal_classes(text)`, `recorded(folder,
*keys)`, `tool_week_record(repo, day)`, `compare(records, state)`, `counts(records)`, `RECORD_FIELDS`,
`OPTIONAL_FIELDS`, `STATUSES`.

## `awb/writing.py` (T-50 to T-56)

```python
@dataclass
class Tell: line: int; cls: str; blocking: bool; hint: str   # hint names the rule, never quotes more than one word
def check_text(text: str, mode: str = "doc", scope: str = "tcp") -> tuple[list[Tell], dict]   # (tells, metrics)
def check_file(path: Path, mode: str = "doc", scope: str = "tcp") -> tuple[list[Tell], dict]
```

Blocking classes: `em-dash` (U+2014, and U+2013 used as a dash between spaces), `comma-and-or` (a comma directly
before "and" or "or"), `banned-word` and `banned-phrase` (`rules/banned-words.txt`, `rules/banned-phrases.txt`, whole
words, case-insensitive), `commitment` (I will, I'll, we will, I am raising,
I'm raising, will come back, I promise, I commit), `earlier-mail` (as mentioned, as discussed, in my last mail, as
per my previous, as I wrote), `vendor-name` (scope tcp: words of `rules/vendor-names.txt`), `certification` (BSI, ISO
27001, SOC 2, TISAX, KRITIS, C5, IT-Grundschutz), `bold-lead-list` (a run of three or more bullets where more than one
starts with bold). Reported, not blocking: sentence count, median, mean, variation and 90th percentile of words per
sentence of running prose, words longer than nine letters (count), lists of exactly three items. Rhythm since
2026-12-11 (modes mail and doc, targets in `rules/voice.txt`): `long-sentence` (over 25 words) and `choppy` (three
sentences of 7 words or fewer in a row, an order to the reader excepted) block, so does `closing-summary` (a last
heading Conclusion, Summary or To sum up); `sentence-length` (median outside 14 to 16, mean outside 16 to 18, over 10%
of the sentences above 22 words), `flat-rhythm` (stdev / mean under 0.45), `flat-paragraph`, `rule-of-three`,
`hedge-stack` and `no-concrete` (a technical claim without a number, version, date or region) are reported. With a
profile of `awb voice profile` the check prints the Burrows Delta of the draft as an info line. Headings, tables and the file name are checked too. `awb write check FILE [--mode mail|doc|chat] [--scope
tcp|hcs]` prints `cls  line  hint` and the metrics, exit 1 on a blocking tell.

Package 6 (T-52, T-53) added four reported classes, each with its line, none blocking: `fragment` (a sentence of
running prose, not a bullet item, of at most 12 words that ends with . ! or ? and holds no finite verb; a one-word
answer is not counted), `comma-splice` (two clauses with a verb each joined by a comma alone; a clause opened by if,
when, because and the like, an opening word, a comma before then, so or but, an aside and a short tail are not),
`verdict-heading` (a heading that states a conclusion), `connector` (a connector of `other_connectors` in
`rules/voice.txt`; banned connectors block as banned words). A finite verb is found by rule (auxiliaries,
contractions, a subject pronoun, a base verb at the start, a verb form of a built-in list after a word that is not
a determiner), so the counts are a signal and never a gate. Front matter between two --- lines at the top is not a heading. New metric keys:
`fragments`, `fragment_share` (percent of sentences), `comma_splices`, `headings`, `verdict_headings`,
`his_connectors_per_1000`, `other_connectors_per_1000`. `Rules` carries `connectors` and `other_connectors`.

```python
KEEP_KINDS = ("number", "identifier", "negation", "code block")
@dataclass
class Kept: kind: str; before: int; after: int; lines_before: list[int]; lines_after: list[int]   # .same
def facts_of(text: str) -> dict[str, list[tuple[str, int]]]      # (value, line) per kind, plus "one"
def keep(before: str, after: str) -> list[Kept]                   # V-15, one Kept per kind
def keep_files(before: Path, after: Path) -> list[Kept]
def keep_lines(results: list[Kept]) -> list[str]                  # kinds, counts and lines, never a value
def heading_text(line: str) -> str
```

`awb write keep BEFORE AFTER` (V-15, T-56): numbers (the number words two to ninety as digits; "one" pairs with a 1
the other text has), identifiers (digits and letters, . / : + _ inside, a region such as eu-de, capitals, CamelCase,
inline code, URLs, mail addresses), negations (by count; "not supported" and "unsupported" are the same) and fenced
code blocks. Numbers and identifiers compare as sets, so a repeat the pass merged is no change. List and heading
numbers are structure and are left out. Plain capitalised words are not compared. Exit 1 on any difference, 2 when
a file cannot be read.

The work profile of 2026-10 (proposal 4) added the tells of what he struck out most. Blocking in mode mail and doc,
reported only in mode chat (`CHAT_SOFT`): `bold-lead` (a paragraph that opens with a bold label ending in a colon
or a full stop), `invented-label` (a quoted capitalised coinage next to option, approach, variant and the like),
`weakness` (admissions and hedges: to be honest, I am not sure, sorry for, hopefully, ehrlich gesagt), `sales-tone`
(game changer, state-of-the-art, perfect fit, peace of mind) and `draft-history` (previous draft, updated version,
based on your feedback, I have shortened the text; since 2026-12-23 `WORK_REMARK`: the ledger entry was not written,
the mapping is checked and committed, here is the finished text). `source-trace` (tcp-bqxi, 2026-12-08) joined them: a fact or
file id (KB-XXXX, F-XXXX), a facts release or version (tcp-facts-DATE, fact version, release N of the knowledge
base, grade live, level V3), a check date of a source (checked, read or verified on DATE, as of the fact check,
geprüft am DATE, проверено DATE; not after was, were, wurde: "the behaviour was checked on DATE" is the
evidence line of a docs issue) and "(source: ...)"; `check_file` drops it for a file under reviews/ and STATE.md. `commitment` and `earlier-mail` know a few German forms and
guarantee, rest assured, you can count on. The jargon (gotchas, quirk, pilot light, whole trick) joined
`rules/banned-words.txt` and `rules/banned-phrases.txt`. Reported: `extra-section`, one tell at the first such
heading that names every heading the request did not ask for: with `--request FILE` a heading that shares no
content word (cut to five letters) with the request, without it a heading of `EXTRA_HEADINGS` (summary,
background, next steps, conclusion and the like); the document title is never judged. New metric key
`extra_sections`.

```python
def check_text(text, mode="doc", scope="tcp", request: str | None = None) -> tuple[list[Tell], dict]
def check_file(path, mode="doc", scope="tcp", request: Path | None = None) -> tuple[list[Tell], dict]
def language_of(text: str) -> str                                  # en, de or ru (ru from 30 % Cyrillic letters)
KEEP_ACROSS = ("number", "identifier", "code block")
def keep(before: str, after: str, across: bool = False) -> list[Kept]   # across: two languages
```

`keep(..., across=True)` compares numbers (a comma between digits reads as a point), identifiers (with a Latin
letter or a digit; a hyphenated word gives the facts of its parts, so TCP-Konto keeps TCP) and code blocks, not
negations.

`awb write translate FILE --to de|en|ru [--to ...] [--mode mail|doc] [--scope tcp|hcs] [--model MODEL] [--verify]`
(`awb/translate.py`) writes FILE.<lang>.md next to FILE from the accepted source (no blocking tell; a Russian
source is exempt). The model is reached through the Ask path (`ask.read_key`, `ask.post`, `ask.MODEL`, the
Ask budget) with no name check of the source (B-089); without a readable key (the work user and the owner) through
the client of that user (`ClientModel`: `claude -p --model MODEL --effort medium --tools "" --system-prompt RULES
--strict-mcp-config --disable-slash-commands --no-session-persistence --setting-sources "" --output-format json`,
the source on standard input, the project folder as its folder, `AWB_TRANSLATE_CALL=1` in its environment, at most
`CLIENT_TIMEOUT` seconds; `AWB_TRANSLATE_CLIENT` names another binary). The hooks read that variable
(`hooks._one_answer`): the start of such a call carries the receipt line alone and takes no claim, its prompt gets
no note and its stop is never held; the receipt, the key check of the prompt and the tool hooks stay. With no
client, or when the client gives no answer (an error answer, an exit code, no JSON, `refusal` or `max_tokens`, no
text, the time limit), it writes `<project>/reviews/.translate/<name>.<lang>.prompt.md`, stops with one line (exit
3) and names the reason on standard error, never with a line of the draft. `--verify` proves a
translation the session wrote. The result passes `keep(across=True)` (else exit 1: the model's text goes to
`<name>.<lang>.refused.md` in the prompt folder) and the writing check in the source's mode (exit 1 on a blocking
tell; the Russian copy is exempt). Exit 2 on a usage, read or name-check problem.

```python
def translate(path: Path, langs: list[str], mode="doc", scope="tcp", verify=False, model=None, client_model=None)
    -> tuple[list[Result], list[str]]          # model: (sender, key) or a ClientModel; None asks default_sender,
                                               # then default_client(client_model)
def default_sender() -> tuple | None                               # (ask.post, key) or None
def default_client(model: str | None = None) -> ClientModel | None # the client of this user, None without a binary
def target_path(path: Path, lang: str) -> Path                     # offer.md -> offer.de.md
```

`awb write out FILE [--mode mail|doc] [--scope tcp|hcs] [--request REQUEST] [--verify]` (`awb/writeout.py`, 2026-12-24)
checks FILE, translates a snapshot of it in `reviews/.translate/out/` and only then writes master and Russian copy into
`deliverables/`; it prints the Russian text, `result: 0 blocking`, `source:` (a FILE elsewhere in the project),
`master:` and `copy:`. Exit 0 in place, 1 refused, 2 usage or read problem, 3 the prompt is written. The records of who
wrote a file are `reviews/.translate/made/<path>.json` with `sha256` and `source`:

```python
def record_made(root: Path, path: Path, source: str = "") -> None  # awb/translate.py; source: text_hash of the master
def made_from(root: Path, path: Path) -> str | None                # None: not recorded or changed since
```

The drafting skill (T-51, U-12) is `seal/work-claude/skills/drafting/SKILL.md`. `seal/setup.sh` installs it with
the other client files (`CLIENT_FILES`) to `~/.claude/skills/drafting/SKILL.md` of the work user (owner root, mode
644) and sets the immutable flag on the file and on both skill folders. `seal/verify.sh` checks the copy and the
flags. The work user's CLAUDE.md sends every text in his name through it.

`awb voice learn DRAFT SENT`: no content check runs on either file (B-089); the sent text of `awb voice learn DRAFT -` is still wiped by the intake. Writes the pair to `<shared>/voice/pairs/<date>-<n>/`
and a report `<shared>/voice/suggestions-<date>.md`: words and phrases he removed (in DRAFT, not in SENT), words he
added, the change in sentence length and in comma-before-and/or rate, and candidate additions to the banned lists
(a removed word that occurs in two or more pairs). Nothing is added to the rules without his edit.

## `awb/review.py` and `workflows/review.js` (V-01 to V-20, first part)

Per deliverable `<project>/deliverables/<name>`, a folder `<project>/reviews/<name>/`:

- `awb review init DELIVERABLE --request FILE --tier 0..3 --budget WORDS [--reader TEXT]`: writes `contract.md` (the
  request as given, reader, the questions to answer as a checklist he fills, out of scope, budget, tier). The request
  No content check runs on the request (B-089).
- `awb review claims DELIVERABLE`: writes `claims.tsv` (id, line, kind, risk, sentence up to 200 characters,
  evidence, grade, verdict) with every sentence that carries a number, a price, a negation, an identifier shaped like
  a flavor, a version, an API path or a URL. Risk high for negatives, prices, numbers that enter a total,
  identifiers. Existing rows keep their evidence and verdict when the file is written again.
- `awb review l0 DELIVERABLE`: runs `writing.check_file` (mode from the contract), the word count
  against the budget and the claim list: every high-risk claim needs an evidence path that exists (relative to the
  project) and a verdict of supported, contradicted or unknown; contradicted blocks; unknown blocks from tier 2.
  Prints the result, exit 1 when blocked.
- `awb review pass DELIVERABLE`: runs l0; for tier 3 also requires `lenses/*.json` files whose findings have no
  blocking item without the outcome confirmed-fixed or refuted; writes `record.json` with the sha256 of the
  deliverable, tier, date, l0 result and lens summary. Exit 1 when it cannot pass.
- `review.status(project: Path) -> list[dict]` and `awb review status [PROJECT]`: every file under deliverables/ with
  record state valid, missing or stale (hash differs).
- `workflows/review.js`: a saved Claude Code workflow for tier 2 and 3 (blind verification of high-risk claims with
  open questions and no draft, one lens per platform plus a partner lens with fixed yes/no questions, a refute agent
  for every blocking finding, results as JSON into `reviews/<name>/lenses/`). It cannot be run in tests: check it with
  `node --check` and a unit test that the phases and the output path are in the file.

## `awb/review.py`, the workflows and `awb/calibrate.py` (V-01 to V-20, second part, 2026-09-25)

```python
KB_FILE = "kb.tsv"; SETTLING_GRADES = ("live", "contract"); SEND_TIER = 3; REQUEST_KIND = "request"
CLOSED_OUTCOMES = ("confirmed-fixed", "refuted", "softened")
class Contract: ...; lowered: str = ""                     # his words when he lowered the tier (decision 14)
def init(deliverable, request, tier, budget, reader=None, mode="doc", force=False, register_path=None,
         today=None, lowered=None) -> Path                   # lowered needs a tier below 3, passes the name check
def kb_candidates(sentence, scope="tcp", kb_where=None, today=None, limit=3) -> list[dict]   # V-04
def render_kb(rows, candidates) -> str                        # kb.tsv: id, risk, "KB-XXXX grade checked state"
def write_claims(deliverable, register_path=None, kb_where=None, today=None) -> ClaimsResult   # + kb_path, kb_rows
def l0(deliverable, register_path=None, kb_where=None) -> L0Result
def run_pass(deliverable, register_path=None, today=None, kb_where=None) -> PassResult
def lens_counts(folder, register_path=None) -> list[dict]     # per lens: kind, findings, blocking, open_blocking,
                                                              # open_other, refuted, confirmed_fixed, softened,
                                                              # plausible, dropped, state (V-12)
def claim_counts(path) -> dict; def contract_counts(path, contract) -> dict; def run_counts(folder) -> dict
SEND_OK, SEND_WARN, SEND_REFUSE = "ok", "warn", "refuse"
def send_check(project, file, for_customer, register_path=None) -> tuple[str, str]   # decision 15
```

- Evidence `kb:KB-XXXX` in claims.tsv: the entry must exist, not be retired and not have expired; a high-risk claim
  needs the grade live or contract (V-04). The state column of kb.tsv says settles, lead or expired.
- record.json keeps its old keys and adds `contract` (tier, budget, mode, scope, lowered, questions, ticked),
  `claims` (rows, high, by_verdict, by_grade, kb_evidence), `per_lens`, `run` (agents, tokens from the lens files)
  and `open_points` (unknown claims, open findings that do not block) (V-18).
- `bucket.put` calls `send_check` first: refuse raises BucketError, warn prints one line to standard error. A
  project without a customer (`none`) is internal.
- `workflows/review.js`: the blind verification runs first, then the lenses with its results in their prompts
  (V-11); a lens finding carries quote, true, evidence and replacement and is dropped and counted in `dropped`
  without a quote or claim id and without evidence or a source (V-09); the refute agent answers confirmed, refuted
  or plausible (V-12); the prepare step takes only high-risk rows with an empty verdict (V-14); verify.json carries
  `run` with the agent runs and the tokens spent (V-18). The phases and the files are those of the first part.
- `workflows/request-check.js` (L6, V-16): phases Request check and Record, one agent that reads only contract.md,
  claims.tsv and the text; writes `lenses/request-check.json` with kind "request", the questions (answered, line)
  and findings: an unanswered question and an overclaim are blocking (MISREAD, MISLEADING), extra content is
  major (EXTRA). No answer at all is one blocking finding.
- `workflows/final-check.js` (FX, 2026-10-27): phases Final check and Record. Args {project, deliverable, date}; a
  deliverable outside deliverables/ or one that ends in `.final.md` throws. One agent with `model: 'fable'` and
  `effort: 'max'` reads input/, SCOPE.md, STATE.md, OPEN.md, evidence/, reviews/FILE/ and the draft and writes
  `deliverables/STEM.final.md` and `reviews/FILE/final-check.md`; the Record agent writes `reviews/FILE/final-check.json`:
  {kind: "final-check", deliverable, date, model: "Fable 5.2", effort, final, table, final_written,
  table_written, draft_bytes, final_bytes, questions, answered, dropped, invented, caveats, unsupported, open_points,
  final_sha256}. final_sha256 (RV2) is the `sha256sum` of the final text the agent returns, "" when it is not 64 hex.
- `review.final_name(name) -> str` (deliverables/STEM.final.md), `review.final_check(project, name) -> dict | None`
  ({date, model, effort, final, table, open_points, final_sha256}; None for a missing file, another kind or another
  deliverable) and `awb review show deliverables/FILE`. `bindings` never reads final-check.json.
- RV2: `review.fx_exemption(project, rel) -> FxState(exempt, reason, record)`: exempt when deliverables/REL is the
  final text named by a final-check.json whose final_sha256 is the hash of the file now; reason `FX_CHANGED` or
  `FX_NO_HASH` when a record names it but does not stand in. While exempt, `run_pass` skips the blind check of RV1
  and records `final_check`; `send_check` accepts a tier 3 record without a request lens. `workflows/review.js`
  takes `after_fx: true` (only for a `.final.md`): no blind verification and no verify.json, the platform lenses and
  the partner lens only. A final text is name-checked under the name of its draft (`_checked_path`), because the
  name check takes x.final.md for a web address.
- RV1: at tier 3 `run_pass` refuses when a verify lens (kind or file name verify) holds 0 claims while the text has
  high-risk claims whose row does not cite a blind answer of an earlier round (evidence/review/SLUG/C-N.md, a file
  that exists). The prepare step of review.js returns `preset` and the script stops before the blind phase when no
  question is left and preset is above 0.
- `awb/calibrate.py` and `calibration/cases.json` (document 06, section 8): `load(path=None)`, `run(path=None) ->
  Report(rows, caught, missed, not_run, clean, false_alarms, ok)`, `main(argv)`; `awb review calibrate [--json]`.
  Script steps writing, names, l0 and keep run in a temporary folder with a register of the invented names of the
  set; the steps workflow and price are listed as not run. `MAX_FALSE_ALARMS = 2`. Exit 1 on a missed case or too
  many false alarms. `score_lenses(project, path=None) -> list[LensRow(id, cls, state, by)]` and `awb review calibrate
  --lenses PROJECT` score a run of the workflows over `calibration/workflow-cases.json` (13 cases: 8 defects for
  the model steps, 5 clean texts built on live entries); `EXTRA_CLASSES` count an EXTRA finding as caught.

## The run of 2026-09-25 afternoon: leftovers, pictures, package 7

- `gate`: `parse_push_lines(text)`, `pushed_commits(repo, updates)`, `_scan_pushed(repo, updates, matcher)`,
  `push_hook_script(...)`; `awb gate --pushed [--repo PATH]` reads the pre-push lines on standard input and scans
  every file of every pushed commit (labels `commit:path`). `install_hook` writes `pre-push` next to `pre-commit`
  (a foreign `pre-push` is refused without `--force`). The Workbench has `hooks/pre-push`. `_detect_keypair`: a key
  id of 20 capitals and digits followed on the same or the next line by 40 letters and digits in both cases is a
  secret.
- `hooks`: `SECTION_CHARS = 5000` per file and `START_CHARS = 12000` for all files of the start context; the
  checks always follow and say what was cut.
- `planted.CASES`: 101 cases (21 before). `patterns`: an IBAN in lower case (the checksum decides) and a phone
  number with the prefix 00 are found.
- `kb`: `SCOPE_FILE = "SCOPE"`, `folder_scope(where)`; `add` refuses a fact whose scope is not the one the base
  holds. `~/tcp-kb` holds tcp (his decision: HCS gets a project of its own).
- `review`: `_FLAVOR_ANY_RE` puts any flavor-shaped name (s9.huge.8, c7t.28xlarge.4.physical) into the claim list,
  `_MASK_RE` a network mask such as /29. `workflows/review.js` takes `args.mirrors` (default /srv/tcp-mirrors) and
  records the output tokens of the turn over its run (`budget.spent()` is shared by everything that runs).
- `awb/images.py`: `pictures(src, kind)`, `hold(p, customer, file_id, src, kind, encrypted=False)`,
  `held(p, customer=None)`, `release(p, customer, file_id, numbers=None, project=None)`, `project_folder`,
  `load_manifest`, `folder`, `ImageError`; `awb images list [CUST]`,
  `awb images release CUST FILEID N...|--all [--project CODE]` (the pictures land in `input/FILEID-img/` of the
  project, in the outbox of a customer without a project). The intake holds the
  pictures of every file before its original moves; in an encrypted vault each picture is sealed and released
  through `open_file` of the vault daemon; a release checks the hash of the manifest.
- `awb/tcp/sweep.py`: `Handles(path)` with `handle(kind, rid, name)`, `resolve(handle)`, `mask(text)`, `save()`;
  `sweep(lister, today, handles) -> SweepReport(items, unknown, counts)`, `report_lines(rep)`; `awb cloud sweep`.
  Tags `awb-project` and `awb-expiry`; idle is a stopped server, a disk attached to nothing, an address bound to
  nothing. Names are never kept, the handle file holds handle and id only.
- `awb/tcp/sweep.py` (2026-10-12): `sweep(lister, today, handles, known=None, sources=SOURCES)`; `SOURCES` the
  servers, disks and elastic IPs, `NETWORK_SOURCES` the VPCs, subnets, security groups, shared ELB load balancers,
  listeners and pools and NAT gateways as (kind, service, path, key, paging, query, project header),
  `ALL_SOURCES` both (the command line); a source with a query or the project header calls
  `lister(service, path, key, paging, query=, project_header=)`. With `known`, a resource with a project tag that
  no project lists gets the reason `not in RESOURCES.md`. `name_tags(name)` reads the tags of the lab name
  `<code>-lab-<YYYYMMDD>-<rand>`. `SweepReport.not_swept` names what the sweep cannot list yet (`NOT_SWEPT`:
  dedicated ELB). `Handles.rebind(handle, rid)` and `Handles.drop(handle)` for a handle given before its id was
  known. `cloud.Client.list(..., headers=None)` and `get(..., headers=None)` send headers with every page.
  `open_handles(p) -> (Handles, line)`: the shared handles when this user may read and write them, else
  `owner_handles_path()` (`$XDG_STATE_HOME/awb/handles.json`, default `~/.local/state/awb/`) with the line that
  says so; SweepError when neither can be used. `Handles.save()` raises SweepError, never OSError.

## Candidate rules (his decision: treat them as names)

In `intake.unknown_candidates` and `intake.STRONG_RULES`: a capitalised two-word run at a sentence start is a
candidate unless both words are in `rules/stop-words.txt` or in a small list of sentence-opening words kept in
`rules/sentence-openers.txt`; "First von|van|de|zu|vom|zur Last" is a candidate when the first word is not a German
noun by suffix (-ung, -heit, -keit, -schaft, -tion, -ment, -tät, -ismus, -nis, -tur, -ik, -ei, -er) and not in the
stop words; "Last, First" (two capitalised words around a comma, each 3 to 20 letters, not both in the stop words, not
inside a comma list of three or more capitalised words) is a candidate. A keep list in the vault
(`Paths.keep_list`, one phrase per line, `awb register keep PHRASE`, `awb register keep --list` on the vault side)
removes reviewed phrases from future candidates. In `matcher`: a registered form of 3 or 4 letters also matches glued
inside an identifier token when the rest of the token is digits or one of the affixes in `rules/glue-affixes.txt`
(backup, prod, dev, test, stage, vpn, db, srv, web, app, fw, lb, net, vpc, mail, dc, k8s, cluster, data, share, sql,
bkp, log, mon, gw, api, portal, cloud, ext, int). Update the spec tests that asserted the old behaviour.

## Signatures the builders and the integration added (2026-09-22)

Recorded here so that the next builder works against them. Each module keeps `main(argv) -> int`.

- `vault`: `VaultRateLimited(VaultUnavailable)` (check and gate wait up to 90 s on it), `ping(sock) -> str`,
  `admin_call(op, sock=None, **fields) -> dict`, `seal_path(path, passphrase, homedir) -> Path`,
  `plaintext_files(p)`, `encrypt_vault(p, passphrase) -> int`, `Daemon(p=None, *, admin_sock, check_sock,
  rate_limit, rate_window)` with `start`, `stop`, `serve_forever`, `state`, `stopping`.
- `check`: `CheckUnavailable(register.RegisterError)`, `register_source(path) -> (LOCAL|MISSING|REMOTE, entries)`,
  `LocalCheck`, `RemoteCheck(sock, rate_wait=0.0)` with `ping`, `scan`, `name_spans`, `checker(path,
  rate_wait=0.0)`, `remote_socket()`. MISSING is a readable vault folder without any register: `check_text` treats
  it as empty, every command and hook refuses or warns on it.
- `register`: `encrypted_path(path)`, `parse(content)`, `render(entries)`.
- `hooks`: `client_settings(prefix)`, `command_prefix(executable=None)`, `name_hits`, `file_hits`, `project_root`,
  `hook_prompt|hook_post_write|hook_stop|hook_session_start(data) -> int`, `Unavailable`. A usage or internal
  error exits 1, never 2.
- `seal`: `Result`, `owner_home(p, conf=None)`, `forbidden_groups(home)`, `run_checks(p=None, home=None)`.
- `kb`: `Entry` (with `retired`, `why`, `is_retired`), `KBError`, `Refused(KBError)` (`.reasons`, `.similar`),
  `add(statement, *, scope, tags, grade, cls, source, tried=(), checked=None, force_new=False, where=None,
  register_path=None, today=None)`, `amend(kb_id, statement, *, checked=None, force_new=False, where=None,
  register_path=None, today=None)`, `retire(kb_id, why, *, where=None, register_path=None, today=None)`, `find`,
  `expired(where=None, today=None)`, `get`, `load`, `briefing`, `similar`, `screen`, `parse`, `render`,
  `write_index`. `where` is a `config.Paths` or a folder. `find`, `briefing`, `expired` and the index leave a
  retired entry out; `get`, `load` and `show` still return it.
- `ledger`: `Entry`, `LedgerError`, `Refused`, `add(kind, done, *, project, customer, partner, tags, outcome,
  deliverables, open_items, day, p)`, `load`, `group`, `render`, `report(by, start, end, fmt, p) -> text`
  (B-088: the texts as written), `append_line(path, obj)`; `ensure_checkable`, `hit_indexes` and `_detectors` stay for
  `projectfacts.export_hits` (the texts that leave the host). `ledger.screen`, `screen_fields`, `check_entry` and
  `withhold` are gone, so are `career.check_entry` and `projectfacts.withhold`; `Refused` is kept for the callers that
  catch it and no text check raises it.
- `career`: `Entry`, `Update`, `CareerError`, `Refused`, `add(title, role, stack, outcome, cv_line, *, tags=(),
  day=None, p=None)`, `load`, `draft`, `update(p, since, day) -> Update`, `last_update`, `days_since_update`,
  `due(p, day) -> (days, due)`.
- `writing`: `WritingError`, `Refused`, `Rules`, `load_rules(rules_dir=None)`, `learn(draft, sent, p=None, day=None)`,
  `MODES`, `SCOPES`, `BLOCKING`, `REPORTED`, `CLASSES`; package 6: `Kept`, `KEEP_KINDS`, `facts_of`, `keep`,
  `keep_files`, `keep_lines`, `heading_text`.
- `review`: `ReviewError`, `Refused`, `init`, `write_claims`, `l0`, `run_pass`, `status`, `lens_summary`,
  `find_project`, `locate`, `review_dir`, `sha256_file`; `status` rows are `{"file", "state", "tier"}`.
- `intake` (candidate rules): `unknown_candidates(text, known, rules=..., keep=())`, `keep_key`, `load_keep(p)`,
  `keep_phrase(p, phrase) -> (added, count)`.
- Integration: `config.make_dir(path, mode, *, shared=False)` (the shared side of a sealed host is a setgid tree
  that belongs to the work user: a new folder takes the group bits of its setgid parent, an existing setgid folder
  or a folder of another user is left alone; `ensure_layout`, the intake and `report` use it).
  `intake.IntakeResult.unsealed: int = 0`, `intake.vault_encrypted(p)`, `intake.seal(p, path) -> reason | None`:
  in an encrypted vault every original and private report is sealed right after it is written; `awb intake` exits
  2 when a file could not be sealed. `projects.spawn` runs where the register cannot be read (an encrypted vault, the
  work user): names go through the check socket. On the work side a customer code counts when an intake issued it
  (its outbox folder). `awb init` leaves an encrypted register alone.
  `draft_gate(data, root) -> list[str]` (in `hook_stop`): one line per draft the reply shows before a clean
  `awb write check` or `awb write out` of it in the same turn; `read_turn(transcript) -> _Turn`. A mail in the reply itself is cut out by
  `replymail.drafts(text) -> [(line, draft)] | None` and checked in process; None (not sure) asks for a file.
  `writing.without_owner_block(text)` leaves the block "For you, not part of the text" out of a mail.

## Public names added by the reviews of release 2 (2026-09-22), written down 2026-09-24

- `codes.fold_for_codes(text) -> str`: the text the way a reader sees a code in it (NFKC, invisible characters
  dropped, every dash-like character read as a hyphen).
- `codes.count_codes(text) -> tuple[int, int]`: (register codes, project codes), look-alike forms included.
- `codes.project_platform(folder) -> str`: `hcs` for an `hcs-` project folder, `tcp` for every other one.
- `check.CheckRateLimited(CheckUnavailable)`: the vault daemon refused a check for its rate limit; it passes within
  a minute.
- `vault.vault_lock(p, wait=None)`: the exclusive lock on the vault folder for one intake or one encryption.
- `vault.CHECK_CHUNK = 600_000`, `vault.CHECK_OVERLAP = 20_000`: characters per check request and the overlap of
  two neighbouring chunks.
- `hooks.for_this_user() -> bool`: false when the root host file names another work user.
- `hooks.Unavailable(reason, rate=False)`: a check could not run; `rate` marks the rate limit of the daemon.
- `review.bindings(folder) -> dict`: the hashes of contract.md, claims.tsv and every lens file a record is bound to.
- `review.UNREADABLE = "unreadable"`, `review.UNREADABLE_KINDS`: a deliverable of these kinds never gets a record.
- `review.L0Result.sha256`: the hash of exactly the bytes the level-0 check read.
- `writing.rendered(text) -> str`: the prose as a reader sees it once rendered, line by line.
- `patterns.PLATFORM_DOMAINS`: the public hosts of the platform and how many labels may stand in front of each.

## Package 1 (2026-09-24): fixes before the seal

- `seal/work-claude/CLAUDE.md`: the work rules, at most 60 lines (tests/test_work_rules.py, tests/test_seal.py).
- `projects.RULES_FILE`: the work rules. A spawned project imports them, never the developer instructions.
- `projects.spawn` installs the commit gate into the new project (`gate.install_hook`) after its first commit; a
  project whose gate cannot be installed is not created.
- `config.work_user() -> str | None`: the work user of the root host file (`HOST_CONF`), never of `AWB_CONF`.
- `config.is_work_user() -> bool`. For the work user `config.paths()` and `config.host_conf()` read the root host
  file alone: the environment and `AWB_CONF` are left out.
- `gate.INSTALLED_AWB`, `gate.HOOK_MARK`, `gate.hook_fallback() -> str`.
- `gate.staged_blobs(repo) -> list[tuple[str, bytes | None]]`: the staged added or modified files and their content.
- `gate.hook_script(fallback=None, *, kb=False, installed=INSTALLED_AWB) -> str`: the text of a pre-commit hook:
  the self-test of the gate, then `gate --staged`, then with `kb` also `kb verify --staged`. Any failure refuses.
- `gate.install_hook(repo, *, kb=False, force=False, fallback=None, installed=INSTALLED_AWB) -> Path`: writes
  `.git/hooks/pre-commit`; refuses a repository with core.hooksPath and, without `force`, a hook of another tool.
  Command line: `awb gate --install [--kb] [--force] [--repo PATH]`.
- `hooks/pre-commit` of the Workbench repository: the self-test first, then `--staged`.
- `hooks.hook_pre_write(data) -> int`; `hooks.client_settings` carries seven hooks on six events (PreToolUse twice: pre-write and pre-tool); `hooks.HOOKS` adds `selftest`.
- `kb.verify_text(text, name, register_path) -> list[str]`: the checks of `add` over one entry file (form, fields,
  expiry, tags, the text checks, negatives), without the near-duplicate scan.
- `kb.verify(files=(), *, staged_repo=None, register_path=None) -> list[tuple[str, str]]`: (file, reason); a staged
  deletion of an entry is a reason. Command line: `awb kb verify [--staged] [--repo PATH] [PATH...]`, exit 0
  clean, 1 problems, 2 error.

## The anteroom (2026-09-24): the bucket chain, the self-test and the second check of the intake, names back

- `awb/planted.py`: `CODE`, `FORM`, `SHORT` (the invented form of tests/fixtures.py SELFTEST_FORM), `CASES` (label,
  text, class the matcher must report, whether the second check must find it too), `entries()`.
- `intake.SECOND_CLASS = "possible-name"`, `intake.skeleton(text) -> str`, `_Engine.second_hits(text) -> list[Span]`
  (whole words folded to their letters and joined, compared with every registered variant; a single lower-case
  word under six letters and a kept phrase are left out), `_Engine.leaks(text)` (final_hits and second_hits).
  Every output and the public report pass `leaks`.
- `intake.selftest() -> list[str]`: every planted case through an engine of its own; `intake.run` refuses with
  IntakeError before reading anything when it fails.
- `awb/obs.py`: `OBSError(message, status, code)`, `Keys(ak, sk)` (values hidden from repr), `keys_from_pass(entry)`,
  `keys_from_reference("pass:<entry>")`, `Listing(objects, prefixes)`, `Client(bucket, keys, region="eu-de",
  endpoint=None)` with `list(prefix, delimiter, page)`, `head`, `get`, `put_bytes`, `put_file`, `copy`, `delete`.
  Native V2 signing; errors carry the status and the OBS code only.
- `awb/bucket.py`: `IN`, `OUT`, `PULLED`, `BucketError`, `settings()`, `client()`, `months(c)`, `project_folders(c)`,
  `find_folder(c, code)`, `ensure_folder(c, project) -> (folder, created)`, `sync(p, c) -> lines`, `pulled(p)`,
  `pull(p, c, code, again=False) -> dict`, `put(p, c, code, file, replace=False, reveal=False) -> (key, stats)`,
  `move(p, c, old, code) -> dict`, `main(argv)`, `ORIGINALS`, `owner_terminal(what)`. Refused as the work user;
  `pull`, `move` and `KeyServiceClient.get` of a key under in/ refused inside an assistant session (review R6).
- `awb/reveal.py`: `RevealError`, `display_forms(entries)`, `reveal_text(text, entries) -> (text, stats)`,
  `session_places(p)`, `owner_side()`, `write_named(text, out, p, replace=False) -> stats`, `main(argv)`.
- `cli.DELEGATED` carries `bucket` and `reveal`.

## Package 3, first part (2026-09-24): prices, the cloud client, tenant jobs

- `awb/jobs.py` (T-60, neutral): `LIST`, `EMPTY`, `UNKNOWN`, `EXIT_STOPPED = 3`,
  `DEFAULT_BUDGET = 100.0`, `Listing(state, items, reason)` with `of(items)`, `unknown(reason)`, `known`,
  `describe()` and no truth value, `MISSING`, `dig(obj, *path, default=MISSING)`, `JobStopped(done)`,
  `Job(name, state_dir, budget=, out=, clock=)` with `say`, `elapsed`, `remaining`, `is_done`, `done_count`, `mark`,
  `step(key, fn, cost=0)`, `finish`, `retry(fn, attempts=3, delay=2.0, job=None, retry_on=(Exception,),
  sleep=None)`, `pause(seconds)` (every real wait of a job: retry without its own `sleep` and the Retry-After of the
  cloud client; the suite disarms it).
- `awb/sign.py` (neutral): `ALGORITHM = "SDK-HMAC-SHA256"`, `canonical_uri(path)`, `canonical_query(query)`,
  `string_to_sign(method, url, headers, body, date)`, `sign(method, url, headers, body, ak, sk, now=None) -> headers`.
- `awb/tcp/` holds the modules of one platform; no module outside it imports it (T-88, tested).
- `awb/tcp/price.py` (T-85, T-86): `API`, `API_ENV`, `TERMS`, `RESERVED`, `CALCULATOR_HOURS`, `PriceError`,
  `parse_amount(text)`, `parse_number(text) -> Number(value, places)`, `Record` (from_raw, price(term), summary),
  `is_hourly(unit)`, `Fetch(listing, url, fetched_at, cached_at, count, stray, unreadable)` with `records` and
  `source_line()`, `api_url()`, `check_region(region)`, `fetch(service, region, base=, job=, timeout=, now=)`,
  `select(records, flavor=, os_text=, grep=, ids=)`, `table(records)`, `snapshot_dir(p)`,
  `write_snapshot(p, fetch, region, replace=, today=)`, `load_snapshot(path)`, `latest_snapshot(p, region)`,
  `Change`, `Diff`, `diff(old, new)`, `read_sheet(path)`, `RowResult`, `check_row(row, fetch_region, today=,
  max_age=, announced=)`, `selftest(records, today=)`, `SheetReport` (counts, exit_code), `check_sheet(path, fetcher=, today=,
  max_age=, announced=)`, `contract()` (the announced prices, loaded by name), `format_report(report, name)`, `main(argv)`.
- `awb/tcp/pricecontract.py`: the new prices the mirrored service description announces with "from DD.MM.YYYY:".
  `load(base=None) -> Contract(revision, rows)` with `read` and `match(record) -> Hit | None` (same name and the old
  value of the region, pay as you go), `Hit.passed(today)`, `line(today)`, `priced_line(today)`, `summary(today)`,
  `parse(text) -> [Announced(name, date, prices, section)]`. A row it cannot read with certainty is left out.
- `awb/tcp/cloud.py`: `DOMAIN`, `KEYS_ENV`, `ENDPOINT_ENV`, `CloudError(message, status)`, `Response(status, data,
  text)`, `Client(keys, region="eu-de", endpoint=None, timeout=30.0, job=None)` with `request`, `get`,
  `project_id`, `expand(path)`, `list(service, path, key, query=, paging=, limit=, marker_field=, max_pages=)`,
  `settings()`, `mask(value)`, `main(argv)`. Refused as the work user until T-100.
- `cli.DELEGATED` carries `price` (module `tcp.price`) and `cloud` (module `tcp.cloud`).

## The knowledge refresh (2026-09-25): mirrors, the refresh, recheck, the search

- `awb/tcp/mirror.py`: `ORG`, `SD_PAGE`, `ROOT_ENV = "AWB_MIRRORS"`, `SEALED_ROOT`, `DOCS`, `SD`, `MirrorError`,
  `root()`, `owner_side()`, `list_repos(fetch_json=None) -> Listing`, `sync_repo(repo, dest) -> dict`,
  `load_manifest(folder)`, `sync_docs(base, repos, job, only=None) -> counts`, `pdf_text(data)`,
  `sync_sd(base, fetch=None, page=None) -> dict` (None: `SD_PAGE` at the call), `current_sd(base)`, `status(base)`,
  `main(argv)`.
- `awb/tcp/refresh.py`: `PARTS`, `VERDICTS`, `Part(name, lines, overdue, error)`, `refresh_dir(p, day)`,
  `part_mirrors`, `part_prices`, `method_for(entry)`, `worklist(entries, today)`, `part_knowledge`, `part_projects`,
  `part_defaults(p, base, code_root=None)`, `run(p, parts=, update=, today=, max_state_age=, job=) -> (parts,
  report)`, `read_results(path)`, `rejected_batches(rows, plants)`, `apply(rows, plants=, where=, today=) ->
  (applied, calibration)`, `main(argv)`.
- `awb/kb.py`: `recheck(kb_id, grade=, source=, tried=(), checked=None, ...)`; `amend(..., tried=None)` replaces
  the tried texts when given; `concepts(text)` (a word and its stem as one unit); `synonym_groups(path=None)`,
  `expand(q, groups)`, `SYNONYMS_FILE`, `SYNONYM_WEIGHT`, `IDF_POWER`; `bench(questions, where=None, top=5)`,
  `load_bench(path)`. `find` drops question words, "do" and the platform's names from the query, counts a word
  with its stem once, weighs rare words by `IDF_POWER` and credits a group of `rules/kb-synonyms.txt` once per
  entry when a whole term of it is there.
- `cli.DELEGATED` carries `mirror` (module `tcp.mirror`) and `refresh` (module `tcp.refresh`).

## Package 5 (2026-09-25): the life of a project

- `awb/projects.py`: `spawn(..., tags=(), from_outbox=False)` refuses a tag that is not in rules/tags.txt (after
  the word checks) and moves the customer's outbox files into input/; `RESOURCE_COLUMNS`, `RESOURCE_STATES`,
  `NOT_PROJECTS`, `IDLE_DAYS = 30`, `MAX_STATE_LINES = 150`; `open_items(folder)`, `live_resources(folder)`,
  `close(p, code, force=False)` (refused while items or live resources are left), `unregistered(p)`,
  `record(p, project, done, tags=(), outcome="")` (one ledger entry about a project).
- `awb/sessions.py` (T-62): `LIVE_MINUTES = 30`, `claim(p, code, session, now=None) -> other claim or None`,
  `beat(p, code, session, now=None)`, `owner(p, code, now=None)`, `short(session)`.
- `awb/english.py` (T-48): `notes_file(p)`, `last_reply(transcript)`, `note_of(reply)`, `keep(p, note, day=None)`,
  `capture(p, transcript)`, `load(p, month=None)`, `main(argv)` (`awb english list`).
- `awb/hooks.py`: `DRAFT_HOURS = 2`, `draft_ledger(p, root, now=None)` (T-41), `_project_notes` in session start
  (the claim, idle, the size of STATE.md), `_beat` in the prompt hook, `english.capture` in the stop hook.
- `awb/career.py`: `Update.candidates`, `CANDIDATE_KINDS`, `masked(text)`, `ledger_candidates(p, since)` (T-46);
  the command prints the candidates after the draft on standard error.
- `awb/cli.py`: `awb close CODE [--force]`, `awb projects check`, `awb spawn ... --from-outbox`; the delegated
  `english`.

## The red team (2026-09-27): what eight finders got through, closed

Record: `calibration/redteam-2026-09-27.md`. Public names added or changed:

- `patterns.PATTERNS` entries are 4-tuples now (kind, pattern, check, label), the check may return an int (see the
  module section above); `patterns._view(text) -> (view, positions | None)`.
- `matcher._MARKUP_RE` blanks comments, CDATA, processing instructions, declarations and tags with line breaks or
  long attributes; `_Skeleton.find` lets a key of letters start or end inside a run when the rest is digits or, for a
  long key, a glued word of three letters or more; `_fold_char` folds the digits of every script and four more
  look-alike letters (Cyrillic omega, izhitsa, straight u, Latin z with stroke).
- `normalize`: numeric entities without a semicolon and with any digit count, RTF `\uN`, `\xNN`, a quoted printable
  soft break in a text with other QP marks, punycode labels (`_PUNYCODE_RE`), terminal control sequences
  (`_CSI_RE`); `normalize.strip_invisible(text) -> str`.
- `intake._Engine.sanitize` strips the invisible characters of the output, hit or no hit.
- `extract.text`: `MIN_LINE_BLOCK = 24`, `_QUOTE_PREFIX_RE`, `_HEX_DUMP_RE`; `_decoded_blocks` yields 6-tuples
  (start, end, decoded or None, multiline, kind, block) and yields hex blocks that decode to binary; `_decode_hex`
  takes text that is mostly digits; `noscript` text stays in `strip_html`; kind "svg" is read like html.
- `extract.sniff`: a PDF header within the first 1024 bytes, "svg" (`TEXT_KINDS`), HEIF, EMF and WMF as "image".
- `extract.pdf.extract(path, depth=0)`; `keyed_strings(path) -> list[str]` ("key: value" lines of annotation
  contents and subjects, form field values, outline titles and scripts, into `detect_text`); embedded files saved
  with pdfdetach and read as children with `meta["attachment"]` (the saved name) and a note.
- `images.PICTURE_KINDS = ("image", "svg")`, `IMAGE_EXTS` with emz, wmz, heic, heif, avif, ico.
- `planted.CASES`: 180 cases (101 before).

## Arithmetic and migrations (2026-09-30)

`awb/calc.py` (core, R-005): `evaluate(expression, names=None) -> Decimal` (plain arithmetic only, CalcError
otherwise, the message never echoes the expression), `bind(lets) -> dict`, `text(value, places=None) -> str`,
`record(project, expression, lets, result, label="") -> Record` (appends to `<project>/calc/calc.tsv` under a lock,
ids K-1, K-2 ...), `load(project)`, `find(project, id)`, `appears_in(result, sentence) -> bool`. `awb/review.py`
accepts `calc:K-N` as evidence and requires it for a high-risk sentence whose number was computed (`_ARITH_RE`).

`awb/tcp/migrate.py`: `PHASES` (discover, map, estimate, plan, review; worker files, shell or none),
`init(project, source)`, `load_state(project)` (done phases whose artifacts changed turn stale with every later
phase), `next_phase(state)`, `done(project, name) -> list[str]` (the gate; empty means recorded),
`parse_azure_size(size) -> dict | None`, `inventory(project, file, table=None) -> dict`,
`flavors_from_records(records) -> dict[class, list[Flavor]]`, `pick(flavors, vcpu, ram)`,
`map_rows(inventory, classes) -> list[dict]`, `write_mapping`, `load_mapping`,
`estimate(project, fetch_region, term="PAYG", hours=730) -> dict`, `os_tier(os_text)`. The phase files are in
`plugin/skills/azure-to-tcp/phases/`, the workers in `plugin/agents/`.

## The key service (2026-10-01, T-100)

`awb/tcp/keys.py`: `store_entries(root=None)`, `collect(entries, reader)`, `Service(admin_path, call_path,
endpoint=None, paths_fn=config.paths, log_dir=None)` with `start()`, `stop()`, `serve_forever()`;
`fill(body, secrets)`, `request(sock, obj)`, `unlock(sock=None, entries=None, reader=pass_reader)`, `main(argv)`.
The keys.conf setting `lab_writes` (`METHOD service path[,...]`, read and validated by `xchg.read_settings`,
parsed by `xchg.lab_writes_parse` into triples, one call matched by `xchg.lab_write_matches(triple, method, service,
path, query)`) limits the writes of the lab role: `Service._lab_write_allowed(method, service, path, query)`,
refusals `LAB_WRITE_LINE` and, without the line, `LAB_WRITES_MISSING_LINE` (K9); `labwrites.triples()` (module `awb/tcp/labwrites.py`, started as a child by the command so that the key service imports neither lab nor recheckwatch) is the union of the write calls of `recipes/` and
`recheckwatch.DELETES` behind `awb keys lab-writes --from-recipes`.
`send_mail(subject, message) -> str` (F1 step 7) is the one notify request of the owner's processes: it answers
"sent" or "not sent: " and why; `ui.send_mail` and the build runner's `build_units.send_mail` (True when sent) go
through it. The service side of the exchange is `awb/tcp/keys_exchange.py` (`Context`, `serve_*`, `authorise_put`,
`put_problems`, `hold_line`); `awb/tcp/xchg.py` keeps the session side and the owner's settings and is its door.
Admin socket ops: ping, status, load, lock, reload (T2: the vault daemon's hand-over; the line also carries `tenants`,
`settings` and `digest`, a sha256 over their canonical JSON; the child answers its summary and the digest of what it
holds, the parent compares both before `go`; the digest stays on the pair; `load` and `lock` answer `busy` during
it). `ping` and `status` answer `ops` and `release`. Call socket ops: ping, tenants, call. `awb/tcp/cloud.py` gained
`call` and `tenants`, which go through the service for every user. The unit is `seal/awb-keyd.service`.
OBS rule of `call` (K1): for a session (not the owner, not the console) a read (`GET`, `HEAD`, a listing) of `obs` is signed
only for `/` (the buckets), the tags of a bucket (`?tagging` without a key) and any key of a bucket named `<code>-...`
of the project of the call; every other bucket is refused with one line that names the class and never the key. The
exchange buckets stay refused for `call`; the lab bucket is read through op `obs`, under `<code>/in/` and
`<code>/from-session/` of the project only.
Owner listing of the lab bucket (R4): admin op `lab_list` (`prefix`, `delimiter`), checked by
`keys_exchange.lab_list_ok(prefix, delimiter)`: the top with "/", `inbox/` and anything under `<code>/`; it answers
`objects` (key, size, etag), `prefixes` and `modified` like `bucket_list`, whose owner check `owner_list_ok` also
takes `inbox/`. Client side `bucket.KeyServiceClient.lab_list(prefix, delimiter) -> obs.Listing`.

## The file inventories of the host and the buckets (2026-10-29, R4)

`awb/filesinv.py` is `awb files inventory --host|--buckets [--out FILE]` over the rows of `awb/inventory.py` (R3):
`host_rows(p) -> (rows, unreadable)`, `bucket_rows(p, client) -> (rows, folders not listed)`, `check(rows, reg) ->
withheld` (no content check, B-089: a control character in a path only; `reg` is ignored), `finish(rows, stamp)` (`inventory.row_id` per place,
`inventory.group_of`, `inventory.rank`), `make(p, kind, out, client=None, now=None) -> (files, rows, withheld, left)`,
`md5_of_etag(etag)`, `utc_text(value)`, `main(argv)`. The owner bucket check `keys_exchange.owner_key_ok` allows a GET
of `reports/inventory/<place>-<stamp>[-<label>].tsv` (`bucket_layout.INVENTORY_PREFIX`), the laptop inventories the
plan reads; nothing else of `reports/` is read.

## The move plan (2026-10-29, R5)

`awb/filesplan.py` is `awb files plan` (a subcommand of the parser of `awb/filesinv.py`): `make(p, laptop, host,
buckets, put=False, client=None, now=None) -> dict` (folder, laptop counts, listed, pairs, unassigned, notes, key,
stamp), `plan(p, rows, stamp) -> (plan rows, probable pairs, facts)`, `identical(rows)`, `probable(rows, root)`,
`clean_rows(rows, places)`, `newest_name(names, place)`, `laptop_rows(specs, client, tmp)`, `tsv(plan_rows)`,
`markdown(...)`, `add_parser(sub)`, `run(args)`. `PLAN.tsv` has the columns `filesplan.COLUMNS` (id, place, action,
target, project, path, keeper, reason, size). Task BK2 (2026-11-07): `make(..., index=None, taken=None)` (index:
code -> rows of INDEX.md or None, default `read_index(code)` through the key service op obs GET; taken: (key, md5)
of what the imports took, default `taken_in(p)` from `bucket.pulled`), the result gains `buckets` ({action: {rows,
bytes}}); `plan(p, rows, stamp, taken=, fetched=)`, `bucket_part(...)`, `bucket_counts(plan_rows)`,
`bucket_sums(plan_rows)`, `fetched_marks(rows, index)`; `BUCKET_ACTIONS`, `ARCHIVE_DAYS = 30`.
`keys_exchange.index_rows(text, project)` reads the rows of an INDEX.md text. `bucket_layout.PLAN_PREFIX` is `reports/plan/`, `plan_key(stamp)` is
`reports/plan/<stamp>/PLAN.tsv`; `keys_exchange.owner_key_ok` allows a PUT of that key and nothing else under
`reports/plan/`.

`awb/filestidy.py` is `awb files tidy` (task BK3, 2026-11-07; a subcommand of the parser of `awb/filesinv.py`):
`tidy(p, plan, clients=None, only=None, project=None, dry_run=False, confirm=None, now=None, taken=None, say=print)
-> exit code` (clients: {place: client with head, copy, delete and put_file} or a function that makes it, default
`owner_clients()`; confirm(prompt) -> the typed word, default the terminal; taken as in `filesplan.make`),
`read_plan(path) -> (PLAN.tsv, stamp, bucket rows)`, `check_fresh(stamp, now)`, `shape_ok(row, stamp)`,
`summary(rows, stamp)`, `add_parser(sub)`, `run(args)`; `LOG_COLUMNS` (id, action, source, target, result, reason),
`FRESH_HOURS = 24`, `TidyError`. `bucket_layout.TIDY_PREFIX` is `reports/tidy/`, `tidy_key(stamp)` is
`reports/tidy/<stamp>/LOG.tsv`.

## The move plan on the laptop (2026-10-29, R6)

`awb/cleanfiles.py` is `awb clean files plan|apply|undo` (dispatched by `clean.main`): `fetch_plan(spec, client=None)
-> stamp`, `read_plan(path) -> laptop rows`, `local_plan(stamp) -> (stamp, rows)`, `local_inventory() -> {id: row}`
(the `cleaninventory.LOCAL_COLUMNS` rows of `vault/inventory/*.tsv`), `resolve(rows, inv, layout) -> [Step]`,
`check(step, layout, include_onedrive) -> reason`, `free_name(path, taken)`, `move_file(src, dst, sha256) -> Path`,
`show(stamp, client=None, say=print)`, `apply(stamp, go=False, include_onedrive=False, say=print) -> {moved,
skipped}`, `undo(stamp, say=print) -> {back, skipped}`, `main(argv)`. `PLAN_COLUMNS` equals `filesplan.COLUMNS`; `read_plan` reads PLAN.tsv by the names of its header and refuses
one without a column of `PLAN_NEEDS` (id, place, action, target, project); the
journal `vault/moves/<stamp>.tsv` has `JOURNAL_COLUMNS` (id, from, to, sha256). `awb/laptop.py` gained the layout
root: `layout_root()`, `save_layout(root)`, `layout_project(code)`, `layout_dir(code, month=None)`, `clean_dir(code)`,
`use(code, month=None)`; `work_dir` and `project_of_dir` know the layout. `awb clean layout [ROOT] [--save]` and
`awb clean use --month` are in `awb/clean.py`; `cleanfetch.fetch` without `to` takes `out/` of the layout.

## The local model pass of awb clean (2026-11-12, B-051)

`awb/cleanlm.py` is `awb clean --llm`, `awb clean teach` and `awb clean measure` (dispatched by `clean.main`):
`check_url(url, resolve=socket.getaddrinfo) -> url` (http or https to 127.0.0.1, ::1 or a localhost that resolves to
loopback only, else `LLMError(REFUSED)`), `Model(url=None, model=None, timeout=None)` with `ask(piece) -> [{text,
kind}] | None` and the counters `sent` and `missed` (an opener with an empty `ProxyHandler`), `parse_spans(content)`,
`pieces(text, size=PIECE)`, `public_terms()`, `model_pass(engine, body, where, model, taken, public=None, keep=())
-> (body, counts, stats)`, `stats_line(stats)`, `teach(action, word, kind=None)`, `teach_entries()`,
`keep_words()`, `wipe_words()`, `teach_lines()`, `engine(entries, wipe=())` (the intake engine, with taught wipe
words a subclass whose `raw_spans` adds their spans of class person, company or place), `measure(url=None,
use_model=False, only=None, pack=None, say=print, model=None) -> counts`, `teach_main(argv)`, `measure_main(argv)`.
`clean.run(..., llm=None)` and `clean.run_files(..., llm=None)` take a `Model`; `FileResult.llm` holds the counts of
the pass and the report gains a section `## Local model` with one line per file. `clean_compare.clean_once(case,
root, kind, llm=None)` of the wipe pack passes it on. teach.tsv in the vault folder of the laptop has the columns
action (keep or wipe), kind (`-` for keep) and the word.

## The deploy (2026-10-07, T1)

`awb/deploy.py`, `awb deploy` (DELEGATED, refused for the work user). `main(argv, *, root=OPT, etc=Path("/etc"),
run_dir=Path("/run"), runner=subprocess.run, geteuid=os.geteuid, **more)`; `more` fills the other fields of `Host`
(`environ`, `module_file`, `getpwnam`, `getgrouplist`, `clock`, `sleep`, `cwd`, `bin`, `daemons`, `web_root`,
`chown`). Hidden
subcommands, run by root as the owner and refused as root: `plan --json [options]`, `archive COMMIT` (the `git
archive` stream on standard output), `unlock`, `status --json [--probe SOCKET]...`. The build runner (SB1):
`is_build_runner(argv)`, `active_task_units(runner) -> list[str] | None`, `build_runner_action(show, runner, reason)
-> (action, reason, wanted)`; the plan carries `build_restart_wanted` (bool) and root writes
`<build_root>/runs/restart-wanted` (`restart_wanted_path(host)`, `Host.build_root`, None for `config.build_root()`).
A running task unit (automation review A1): the plan carries `build_busy` (the active task units, None when they
could not be listed); while it is not empty root runs `setup.sh --update --no-build`, writes `<root>/BUILD-PENDING`
(`BUILD_PENDING`, the target; `write_build_pending(root, target)`, `read_build_pending(root) -> str | None`), the
journal's `build` (`pending` or `done`) and restart-wanted; a full update removes the file. `build_pending_line(root)`
is the status line. `Options.wait_build` (`--wait-build`): `Run.wait_build()` lists the task units every
`WAIT_BUILD_POLL` seconds, at most `WAIT_BUILD_TOTAL`, before the journal; a timeout adds `--wait-build` to the
failures. `Options.force` (`--force`): `transfer_hold(board, host, force)` runs before the plan of a real deploy (B-105): it
reads the events file (`open_transfers`: kind `transfer`, id `MACHINE@PID`, started within `TRANSFER_HOURS`, no end,
`Host.pid_alive` for the pid) and raises `Refused` for a live one unless forced; a dead pid is said to be stale.
`seal/setup.sh --update --pending-build` (the `ExecStartPre` of `awb-buildd.service`) runs the build side
alone while the file is there and no task unit is active.
The deploy by task (SB4): `Options.task` (`--task ID`, excludes `--to` and `--rollback`; the plan child gets
`--task ID` and, on a dry run, `--dry-run`); `owner_task(opts, repo, host) -> (target, note)` (fetch of
`refs/heads/main` from `main_git(host)` into FETCH_HEAD, `merge --ff-only` unless a dry run);
`task_record(tid, runs) -> (n, state, commit | None)` reads the newest run as `awb.build.latest` does, without
importing it (`TASK_ID_RE`, `TASK_DEPLOYABLE`: `done`, `green`, `held: push refused`, `held: push pending`);
`build_root(host)`, `main_git(host)`, `build_runs(host)` (`AWB_BUILD_ROOT`, `AWB_BUILD_RUNS` as the build module),
`pull_line(host)`. `owner_plan` refuses for every deploy a deployed commit (with a journal: the release `src`
points at, else the journal's target) unknown to the repository and, unless `--to` or `--rollback`, a target that
does not descend from it. The gate (threat model G2): the plan child runs `owner_gated_plan(opts, repo, host,
show=False)`, which is `owner_plan` followed by `Host.gate` (None: `owner_gate(repo, deployed, target,
register_path=None) -> verdict`, the commit gate over `gate.range_commits(repo, deployed, target)` with
`gate.scan_commits(..., inside=True)`: no content check and no register, `register_path` is ignored); the verdict (`from`, `to`, `commits`, `findings` as (commit, class, `message` or `file`,
count)) becomes a note of the plan (`gate_note`) and a finding is Refused with `gate_refusal` (commit and class,
never a value), as is a gate that cannot run. The root path imports neither
`getpass` nor `socket` nor `awb.vault` nor `awb.tcp.keys`: every function that does is named `owner_*`.

- Units: `templates(tree) -> {unit: {"kind", "files", "dropins"}}` from `seal/*.service`, `seal/web/*.service`,
  `seal/web/*.socket` and `seal/web/*.d/*.conf`; no unit name in the module. `unit_map(tree, installed=None,
  root=OPT) -> UnitMap` with `units`, `imap`, `argvs`, `entries`, `closures`, `reached` and `effects(changed) ->
  Effects` (`units`, `templates`, `sync`, `unmapped`, `every`). `import_map(tree)` follows every import of the
  package at module and function level; `DYNAMIC` names the targets of importlib calls (key: file and function),
  `COMMAND_ONLY` the modules no unit imports, with a reason each; `RULES` the files outside the package. The two
  daemons are found by their command (`DAEMON_COMMANDS`).
- Trees: `DirTree(folder)`, `GitTree(repo, commit, runner)`.
- The plan: `owner_plan(opts, repo, host, tree=None) -> dict` (one JSON object); `validate_plan(plan,
  allowed_units)` (commit ids of 40 hex characters, units from the template set of the installed release, fixed
  actions, kinds and states, boolean flags, printable text).
- Root: `entry_checks(host) -> Caller`, `take_lock(run_dir) -> fd` (`O_CREAT` 0600, `flock`, never unlinked, not
  inherited), `vault_busy(vault)`, `Run(host, caller, plan, opts)` with the steps `start_journal`, `extract`,
  `install`, `daemons`, `services`, `wait`, `unlock`, `read_status`, `sync`, `final_check`, `page`, `finish`;
  `page` (B-046) prints `# ` and the line of `tcp.web.publish.release_page(root, page, label, host)` for `PAGE`
  (`awb/tcp/web/portal.html`) of the release, the web folder `page_web_root(host)` (`Host.web_root`, None:
  `publish.SRV`) and the label `deploy-<short target>`: `page published (backup NAME)`, `page unchanged`, `page
  refused (REASON, the live page stays)` or `page skipped (no FOLDER on this host)`; under root the check runs as
  the owner (`awb web check --emit FILE`) and must hand back the bytes of the release, `Host.chown` owns the page
  and the backup; a refusal is no failure of the run. `page_plan_line(host, target, owner)` is the dry run's line.
  `PACKAGE_DATA` lists `PAGE`, so a change of the page restarts no unit;
  `flip(root, release)` (the exchange of the flip back), `retain(releases, keep)`, `check_archive(tar)`,
  `check_tree(folder)`, `status_lines(journal, status, show)`.
- The drop: `child_env(pw, environ)` (built: `HOME`, `USER`, `LOGNAME`, `SHELL`, `PATH` the secure default,
  `XDG_RUNTIME_DIR`, `LANG` and `TERM` of the caller, `GPG_TTY`), `drop(pw, getgrouplist)` (`user`, `group`,
  `extra_groups`), `as_user(runner, cmd, pw, environ, cwd, ...)`.
- The journal `/opt/tcp-awb/DEPLOYED` (root, 644): `state` (`running`, `done`), `target`, `previous`, `started`,
  `finished`, `boot`, `flip` (the monotonic clock in microseconds, written before setup.sh runs), `units` (unit:
  `action`, `kind`, `result`), `units_from`, `pending`, `running` (unit: the release it was last started on,
  kept by the retention). `/opt/tcp-awb/deploy.log`: one line per run.
- The releases: `/opt/tcp-awb/releases/<commit>/` (and `pre-deploy`, the plain folder of before T1), `src` a
  relative symlink to one of them, `venv/lib/python3.X/site-packages/awb.pth` with the one line `/opt/tcp-awb/src`,
  `/usr/local/bin/awb` the wrapper of T3. `awb/__init__.py` pins `__path__` to its real folder as its first
  statements, so a running process keeps importing from the release it started on.
- `seal/setup.sh --update [--units-only] [--mirrors DIR...]` from a release folder; `AWB_SETUP_OPT` and
  `AWB_SETUP_BIN` move the install root and the bin link for the tests (refused as root; only the code step runs).
  Without `--units-only` the update also runs `step_work_units` after `step_units` (task SU): each unit of
  `seal/work-jobs` is rendered as in the seal and installed with `install -m 0644` only where it differs from the
  installed file; then one `systemctl daemon-reload` and `systemctl enable --now` and `systemctl try-restart` of each changed timer. A
  service is never started, an unchanged unit causes no write, reload or restart, cron.deny and the crontab stay.
- `seal/setup.sh [--dry-run] --suite-venv DIR`: the function `suite_venv`, the venv the suite runs with from a
  read-only export (`python3 -m venv --system-site-packages DIR`, then pip with the `test` extras of `pyproject.toml`,
  never the package), run alone by any user; DIR absolute, outside the repository, `$HOME` and the home of root and of
  every user from uid 1000. The self-build's SB1 calls it for `/srv/awb-build/venv`.
  `seal/web/install.sh [--domain HOST] [--only UNIT...]`.

## Wipe mode and `awb import` (T4, 2026-10-08)

- `awb/intake/wipe/` (the old path `awb.wipe` is the same module, `awb/wipe.py`): the candidate rules (the rules of
  the first release and the rules of DESIGN.md section 2 of the design in presentations/names, which stays outside the
  repository) and the forms a run learns, one module per family (F1 step 8): `basic` (the rules of the first
  release), `lexicon` (the word lists), `proposed` (the rules of proposed mode and `PROPOSED_RULES`), `learned` (the
  learned forms) and `runstate` (the vocabulary, `WipeState`, `bind` and the interface below). Every name answers
  through the package.
  `WipeSpan(start, end, cls, rule)`, classes `person`, `company`, `place`, `unknown` (token word `name`).
  `WipeState(keep)` per engine: `tokens`, `numbers`, `learned` (`_Learned`), `run_exempt` (the words under product
  labels), `keep`, `sources`. `bind(state)`, `candidate_spans(state, text, known) -> list[Span]` (the rule label in
  `Span.form`), `wipe_spans(state, text, names, structured)` (candidates and learned forms), `learn(state, text, names,
  structured) -> list[Span]`, `token_for(state, span, value)`, `token_for_key(state, key)`, `merge_customer_code(text)`,
  `learned_skeletons(state)`, `collect(text, known, state=None) -> list[WipeSpan]`, `wipe_values(text, known, keep)`,
  `keep_key(phrase)`, `skeleton(text)`, `RULE_LABELS`, `LEARNED`, `TOKEN_TEXT`, `TOKEN_RE`, `PROPOSED_RULES`.
  The lists: `rules/known-words.txt`, `rules/known-phrases.txt` (counts, read from two files on), `known-words-de.txt`,
  `known-words-ru.txt`, `first-names.txt`, `talk-words.txt`, `source-platforms.txt`, `standards.txt`, the section german-function of
  `sentence-openers.txt`, the section intake-seed of `allowed-terms.txt` (`_list(name, section, single)`).
  `_noun_compound(word)`, `_noun_value(value)` and `_NOUN_RULES` (a German compound noun of known parts is no name
  for the rules that read a name from its place; the section compound-parts of `known-words-de.txt`), `WipeState.spared`
  ((digest, rule) -> (reason of `SPARED_REASONS`, rule in words), no value).
- `intake._Engine`: `wipe` (a `WipeState`), `keep` (a property over `wipe.keep`), `spans(text, candidates=True)`,
  `final_hits(text, candidates=True)`, `second_hits(text, learned=True)`, `leaks(text, candidates=True)`,
  `learned_forms() -> [(form, class, from)]`; `report.Hit.rule`, `report.Run.stopped|reviewed|learned`,
  `report.wiped_by_rule(run)`, `report.TOKEN_CLASSES`.
- `awb/planted.py`: `WIPE_CASES` (label, text, words that must be unreadable, token class), `CONTROL_TERMS`,
  `CUSTOMER_CASE`, `CUSTOMER_CODE` `CUST-SELF` with the forms of `CUSTOMER_FORM` and `CUSTOMER_SHORT` in `entries()`.
- `awb/words.py`: `update(root=None, out=None) -> (words, phrases, revision)`, `load(path, min_files=2)`,
  `revision(path)`, `corpus(root)`, `mirror_root()`; `WordsError`; `awb words update [--root DIR]`, refused for the work
  user and for a corpus below `MIN_WORDS`.
- `awb/importcmd.py`: `run(p, code, files, *, customer=None, review=False, redo=False, read=None, tty=None, edit=None,
  confirm=None) -> exit code`, `new_customer(p, code) -> (code, the project's own)`, `project_customer_code(code)`,
  `ask_forms(p, customer, read, tty)`; `ImportRefused`. `awb import CODE [FILE...] [--customer CUST-XXXX|new]
  [--review] [--redo]`, refused for the work user and inside an assistant session.
- `bucket.fetch(p, c, code, again=False) -> {"new", "known", "outside", "intake", "files"}`: the download of `pull`
  without the intake.
- `awb/pastein.py` (`awb import CODE --paste`, 2026-10-12): `read_text(data) -> str` (UTF-8, `\n`, not empty, at most
  `MAX_BYTES`), `secret_findings(text) -> [(class, line)]` (the gate's classes `secret`, `private-key` and `token`),
  `run(p, customer, text, kind=None, *, input_dir=None, today=None) -> IntakeResult` (through `intake.run_text`; kind
  `mail`, `transcript`, `table` or none; one copy in `<outbox>/<customer>/`, named `NAMES[kind]`, `<word>-<date>-<n><suffix>`, the number free in the
  outbox and in `input_dir`; the public and the private report as for a file, no original, no `intake_counts`),
  `collapse_mail(text) -> (text, Counter)`, `tokenize_speakers(engine, text)`, `drop_filler(text)`, `column_classes(header)`,
  `parse_table(text)`, `sanitize_table(engine, rows)`; `PasteRefused` (a secret with class and line, an empty or oversize
  paste, a text that is no table), `PasteHeld` (the final check withheld the paste, nothing written), `NAME_RE`.
  `importcmd.run_paste(p, code, kind=None, *, stdin=None, today=None) -> exit code` (checks first, then reads the text:
  `read_stdin(stdin)` to Ctrl-D without an echo on a terminal), `importcmd.paste_hold_line(code)`, `codes.PASTE_HOLD_LINE`.
  Refused for the work user and inside an assistant session with that line. `rulesync.post_input` takes the names of
  pastes (`mail-2026-10-12-1.md`) beside file ids.
- `rulesync.post_input(p, customer, project, file_ids, replaced=False) -> Path` (`<shared>/notices/input-*.json`,
  codes and file ids only), `rulesync.input_notices(p, session_id, root) -> list[str]` (`INPUT`, `REPLACED`), told once
  per session while a copy of the notice still waits in the outbox; `rulesync.notice` joins them to the rules notice.
- `vault.newest_report(p, customer=None, now=None) -> Path`; `awb vault show [FILE] [--customer CUST-XXXX]`.
- `xchg.hold_line(code)`; the owner take holds only a file that gives no copy (cannot be read, or withheld) and the
  mail carries the line; the materials service's customer path never answers 422 for a name, the brief path wipes.
- `candidates.EDITORS` (`vim`, `vi`, `nano` after `VISUAL` and `EDITOR`), `candidates.review(..., next_step=True)`.
- `patterns`: a bare host that a dot and a label with a digit (or two labels) follow is no URL; a number before a
  dotted quad over blanks or a table border is no phone. `extract.text.is_calendar`, `unfold_calendar`.
- The pack: `calibration/redteam/wipe/` holds the nine case modules of the red team (405 cases) and `harness.py`
  (the built engine, nothing patched in); `EXPECTED.md` lists what is left per wipe dimension.

## The price workbook (2026-10-11)

- `awb/xlsxlite.py` (standard library only): `Sheet(name)` with `put(row, col, value, formula=None, style="default")`,
  `freeze_rows`, `widths`; `build(sheets, title=, created=) -> bytes` (deterministic: fixed archive times), `write(path,
  sheets, ...)`, `write_bytes(path, data)` (temp file and rename), `read(path_or_file) -> [SheetData(name,
  rows={row: {col: str|Decimal}})]` (the stored result of a formula; a part with a document type declaration is
  refused), `column_letter`, `column_number`, `ref`, `decimal_text`, `STYLES`; `XlsxError`. A text is always a shared
  string, so a cell that starts with `=` stays text. A formula cell carries the formula and the result the caller
  computed; the workbook asks the spreadsheet program to calculate again on opening.
- `awb/tcp/pricebook.py`: `parse_spec(data, name) -> Spec`, `load_spec(path)`, `Line` (label, service, api, flavor, os, id,
  region, quantity, hours, term, assumption, assumption_de, assumption_en), `mode_term(text)`, `SpecError(problems)`;
  `offered_problems(spec, catalog, today) -> {label: reason}`; `price_line(line, fetch) -> Priced` (raises
  `LineProblem`), `price_spec(spec, fetch_region, skip=None) -> (priced, {label: problem})`; `build(spec_path, out=,
  lang=, against=, fetcher=, record=, project=, today=) -> Result` (raises `SpecError`, `LineRefused(problems)` or
  `PricebookError`); `book_of_spec`, `book_of_workbook`, `load_book`, `compare(old, new) -> Comparison`,
  `comparison_lines`; `TEXT` (the fixed texts, `en` and `de`), `money(value, lang)`. `awb pricebook build|diff`.
  The monthly figure is `round(rate * quantity * hours, 2)` through `calc.evaluate`; the workbook is read back
  and compared with the computed figures before it is written.

## Lab recipes (`awb lab`, 2026-10-11)

- `awb/tcp/lab.py`: `find(name_or_path) -> Path` (a name under `recipes/` (`AWB_RECIPES` in tests) or a .json file),
  `load(path) -> dict`, `validate(recipe)` (refuses a malformed recipe, a value no earlier step gives, a create
  without a teardown or without the tags, a guard the recipe breaks or above `MAX_RESOURCES` 12 and `MAX_LIFETIME`
  120 minutes), `params_of(recipe, ["K=V"]) -> dict`, `confirm_notes(recipe) -> [(where, note)]`,
  `expand(obj, env, loose=False)` (`${var}`, `${base64:var}`, `${int:var}`, `${tags:kv|list|dict}`),
  `dig(answer, "a.b.0")`, `tags_of(project, expiry, form)`, `dry_run_lines(recipe, params, project, tenant)`,
  `list_lines()`, `project_folder(code) -> Path` (an active row of the kind project, the owner's grant where it
  can be read, the working folder not another project's), `run(name, project, tenant, params, *, send=None,
  clock, sleep, now, out, err) -> exit code` (0 passed, 1 a check failed, 2 refused or stopped, 4 a resource left
  live), `main(argv)`; `LabError`, `Stop`, `CheckFailed`, `Interrupted`.
- `Run(recipe, params, project, tenant, folder, handles, *, send, clock, sleep, now, out, err)`: `probe()` (the
  grant through the key service: one read, `None` or the refusal), `execute() -> exit code` (the steps and their
  checks, then `teardown()` in every case, SIGINT and SIGTERM held during the teardown and during a create until
  its row is written), `evidence_path()`, `evidence(path) -> str`, `kb_line(path) -> str | None`; `calls`
  (`CallRecord`), `checks`, `made` (`Resource`: step, kind, type, cost, id, handle, name, state, proof, owner_line,
  lost). A create step may carry `name` (default `${name}`, it holds `${name}` or `${project}` and the call gives
  it) and `find` (`call` a read, then `list` and `field` of the item named like the resource, `field` alone, or
  `status` for an `id_value`; `within` seconds). The row goes in as creating before the call; states creating,
  live, deleted, not created. `projects.live_resources` counts creating and not a row that is not created.
  `send(req) -> answer` takes the request of the call socket of `awb/tcp/keys.py` (op call, role lab, the
  project code) and answers like it.
- `recipes/*.json`: the recipes; `recipes/README.md`: the format. `tests/lab_fake.py`: `FakeKeyService` (an
  invented cloud behind the call socket's answer shape) and `Clock`.

## The reader pages of the console (2026-12-24)

- `awb/tcp/web/factsearch.py`: `find(text, where) -> [(score, entry, lacks)]`, the search of the Knowledge page: the
  mean of `kb.find` and a ranking in which a word of `GROUPS` counts `SAME` of the word itself, a tag of a named
  service `TAG` more and an amount `AMOUNT` more when the question asks how much room there is; below `WEAK` of the
  best score nothing is returned. `lacks` are the words of the question the entry has no word for.
- `reader_api.links(source) -> [url]`: the https addresses of a source.
- `reader_api.rate(record, priced_tiers) -> {"hourly", "tier", "terms"}`: what a price record says per term (`state`
  price, not_offered, free, no_price or unknown, `amount`, `per_month`), the rules of KB-DXYK in one place; `HOURS` is
  730. `price_answer` gives them as `rates` in the order of `records`, with `note`, `fetched_at` and `list_date`.
  `price.REFUSED` starts the reason of a listing for a service name the price API does not know.
- `awb/tcp/web/availability.py`: `build(paths, today=None) -> dict` puts the rows of `factsflavors.build_availability`
  into one row per service with `regions[region].offered` yes, no or open; `answer(paths, query) -> (status, data)` keeps
  it `KEEP_SECONDS` (the snapshots are large and change once a week). Route: `reader_api.ROUTES["/api/availability"]`.
- `deskask.report(p, login, fact, text) -> Path` writes a reader's report as a desk ask of `codes.CONSOLE` (`tcp-read`,
  which `new_project_code` never gives out); `NoFact`, `TooMany` and `devask.AskError` say why not. `deskask.close` of
  such an ask keeps the note in the ask. Way: `gateway.FACT_REPORT` (the session's login goes along as `X-AWB-Login`,
  never the client's) to `create_api.FACT_REPORT` on the project socket.
- `gateway.PasswordRequests(path)`: `allowed(client)`, `ask(login, auth)`, `done(login)` and `open(auth) -> [{login, asked,
  last, count}]`; a row is over once `changed` of the users file is not older than it. The owner reads them as
  `passwords` of `GET /api/owner/project-requests` (null when unreadable).
- `tests/portalpage.py`: `run(code, answers, hash_)` runs the page's own script under node over a tiny DOM.

## The Ask API (2026-10-13)

Two routes of the main host for the console, served by `awb/tcp/web/chat_service.py` (the service behind the Ask page
and the project chat) and passed on by the gateway as reader routes: a session and for the POST the site's own Origin,
Sec-Fetch-Site same-origin or none, one Content-Length of at most 16384 bytes and `application/json`. The owner host
answers 404 Not found. for both, as it does for the Ask page and the chat. The contract is in `docs/api/openapi.yaml`.

- `POST /api/ask` with `{"question": "...", "mail": "...", "request_id": "<32 hex>"}` (`mail`, at most `ask.MAX_MAIL`
  characters, and `request_id` may be left out). It returns when
  the answer is ready. 200: `{"request_id", "answer", "facts", "prices", "tools", "questions_left"}`. `facts` are the
  ids the answer names (`KB-XXXX`) among those a lookup returned. `prices` are the records the live price API handed to
  the model for this answer, each with its `source` line (at most 50); the answer text says which it quotes.
- A refusal is `{"error": "<one sentence>", "reason": "budget|busy|credit|service|error", "questions_left": n|null}`:
  429 and `budget` (the daily budget is used up), 429 and `busy` (another answer is being prepared), 503 and `credit`
  or `service` (the model service gave no answer: `ask.REASONS` by the sentence), 400 for a question that is empty, too long or not a string, 409 for a
  `request_id` of another question, 503 and `error` for a check, the usage record or the model call that failed (a
  model that declined is 422 and `error`).
- `GET /api/ask/budget` returns `Budget`: `questions_left`, `tokens_left`, `daily_questions`, `daily_tokens`, `resets`.
- `chat_service.Conversations.ask_json(question, request_id=None) -> (status, body)` is the one entry. It runs
  `submit("general", ...)`, so the single flight, the budget counter (`ask.spend`,
  `ask.budget_left`, `ask.USAGE_FILE`) and the model call (`self.sender`, `ask.post` by default, `tool_runner` for the
  tools) are those of the Ask page. `citations(name, output)` reads the fact ids and price records out of a tool output;
  they are kept in the table `cites` (by request id) beside `turns`, which keeps its columns.
- One Ask engine (B-022): `chat_service.engine(paths, messages, sender, key, context=None, inputs=None,
  tool_runner=None, names=None, turn=None, usage_required=True) -> str` is the only model loop. `Conversations.run`
  (the chat, the Ask API, the chat service's form page) and `ask.ask` (`awb ask QUESTION`, the page of a bare
  `awb-ask.service`) call it. Before every round it reads the usage record fail closed (`chat_service.budget()`),
  reserves the request's size in the day's tokens and settles it with the reported usage; the tool requests, the
  tool answers and the answer pass `chat_service.screen(text, paths, numeric_price, names)`, which only normalises (B-089).
  `names=None` is the check socket only (the chat); `ask.ask` passes `check.checker(p.register)`. `turn`
  (`chat_service.Turn`) collects the tokens, the tools used and the cited facts and prices, also when the loop
  stops. `reserve_question()` counts one question, returns its day or refuses with `BUDGET_SPENT`. `ask.NotAnswered`
  (the service refused or was never reached) gives the reserved tokens and the question back; any other `AskError` of
  the sender keeps them, since the call may have been charged. A stop is a `ChatError` with the
  chat's sentence (`DECLINED`, `CUT_ANSWER`, `TOOL_LIMIT`, `EMPTY_ANSWER`, ...); `ask.ask` gives it in its own words
  as `AskError` and turns `EMPTY_ANSWER` into "(no answer)". With `usage_required` off (`ask.ask`) a reply without
  a usage record keeps its reservation instead of failing. `ask.py` keeps the settings, the tools, `run_tool`, the
  key file, `post`, the budget file and the page.

## The bucket layout and the owner routes in one place (F1 step 9, 2026-10-16)

- `awb/bucket_layout.py` (standard library alone) owns the layout and the limits of the owner bucket for every side:
  `IN`, `OUT` (`bucket.IN`, `bucket.OUT`, `xchg.IN`), `OWNER_BUCKET` and `REGION` (the defaults of `awb bucket` and
  of `xchg.DEFAULTS`), `MONTH` (the month folder, ASCII digits, `bucket._MONTH_RE`) and `WEB_MONTH` (the web mode's
  spelling with `\d`, which `keys_exchange.WEB_MONTH_RE` and `_WEB_FOLDER_RE` are built from), `folder_of(month,
  code) -> "<YYYY-MM>/<code>/"` (`bucket.ensure_folder`, `bucket.move`, `materials_api.Sources.prefixes`),
  `MAX_UPLOAD` (25 MiB: `materials_api.MAX_FILE`; the gateway keeps `gateway.MAX_UPLOAD` as a copy, it imports no
  module of awb), `MAX_MB` (100: the default of `max_mb` in keys.conf, `Context.max_bytes`), `CONSOLE_SUFFIXES`
  (`materials_api.SUPPORTED`), `TEXT_SUFFIXES` and `IMAGE_SUFFIXES` (`xchg.TEXT_SUFFIXES`, `xchg.IMAGE_SUFFIXES`).
  A module of its own and not `awb/bucket.py`, so that the services reach no bucket client through it.
  `tests/test_bucket_layout.py` holds the copies equal and greps the package for another spelling of the month or
  the limit.
- `gateway.OWNER_ROUTES` is the one table of the owner routes: (method, path, the server's socket attribute,
  whether the query string goes along). `OWNER_PATHS`, `OWNER_ACTIONS`, `OWNER_POSTS` and `owner_route_of(method,
  path) -> (socket, query) | None` (a HEAD is the GET) derive from it; `owner_actions.ROUTES` and
  `owner_actions.PUBLISH` read it. `tests/test_gateway_routes.py` walks the gateway with every operation of the
  contract on its host and holds the table to the contract's owner operations.

## Host-file keys and environment variables that were documented nowhere (F1 step 1, 2026-10-15)

Two keys of the host file (`/etc/awb/paths.conf`, or the file `AWB_CONF` names for a user who is not the work user)
and fifteen `AWB_*` variables. Most variables exist so that a test points a command at a temporary file or a stand-in.
"Not the work user" means the value is left out when `config.is_work_user()` holds.

| Key or variable | Read by | What it sets | Default |
|---|---|---|---|
| `admin_socket` (host file) | `config.paths` | the admin socket of the vault daemon (`Paths.admin_socket`) | `<vault>/admin.sock` |
| `build_push_url` (host file) | `buildrun.Host.from_config` | where the runner pushes a green `main` (with `build_push` yes) | `buildrun.PUSH_URL` |
| `AWB_ADMIN_SOCKET` | `config.paths`, not the work user | the admin socket of the vault daemon, before `admin_socket` | `admin_socket`, then `<vault>/admin.sock` |
| `AWB_CHECK_SOCKET` | `config.paths`, not the work user | the check socket of the vault daemon, before `check_socket` | `/run/awb/check.sock` |
| `AWB_DATASET_AUTHOR` | `tcp.dataset.person_values` | an old author setting: a value still set is searched for in the dataset files, never written | none |
| `AWB_KEYS_ADMIN` | `tcp.keys.admin_socket` | the admin socket of the key service | `<vault>/keys-admin.sock` |
| `AWB_KEYS_CONF` | `tcp.xchg.settings_file` | the owner's settings file of the exchange | `~/.config/awb/keys.conf` |
| `AWB_KEYS_SOCKET` | `tcp.keys.call_socket`, `projects`; `hooks` not for the work user | the call socket of the key service | `/run/awb-keys/cloud.sock` |
| `AWB_OWNER_PUBLISH` | `tcp.web.users` | the copy of the owner secrets | next to a users file of `AWB_WEB_USERS`, else `/etc/awb/owner-publish.json` |
| `AWB_PRICE_API` | `tcp.price`, not the work user | the address of the price API | `tcp.price.API` |
| `AWB_THROTTLE_DIR` | `tcp.throttle` | the folder of the lock files that space the calls to one host | `<tmp>/awb-throttle-<uid>` |
| `AWB_UI_SOURCE` | `tcp.web.publish` | the applied source of the UI queue | `tcp.web.publish.SOURCE` under the owner's home |
| `AWB_WEB_PUBLISH_STATE` | `tcp.web.publish.publish_state` | the state folder of `awb web publish` | `/var/lib/awb-web-publish` |
| `AWB_WEB_ROOT` | `tcp.web.publish` (`--root` wins) | the folder of the console page | `/srv/awb-web` |
| `AWB_WEB_SIGNIN_LOG` | `tcp.web.publish` (`awb web status`) | the sign-in log of the gateway | `/var/lib/awb-web/signin.log` |
| `AWB_WEB_STATUS_SOCKET` | `tcp.web.publish` (`awb web status`) | the status socket of the gateway | `/run/awb-web-status.sock` |
| `AWB_WEB_USERS` | `tcp.web.users` | the users file of the console | `/etc/awb-web/users.json` |

## Documentation reports (`awb docs report`, 2026-12-04, Q-0033; the review of 2026-12-05)

`awb/tcp/docsreport.py`, owner side. A draft of an issue for a repository of `opentelekomcloud-docs` comes from one
active fact of the knowledge base (scope tcp, grade live, inside its check period, a source that names a live call,
a lab run or the price API, a statement that records what the documentation says instead) and one page of the docs
mirror. The module itself posts nothing: its one request is a plain GET of the page source.

- The store: `AWB_DOCS_REPORTS`; on a sealed host `/var/lib/awb-materials/docs-reports` once its marker `.store` is
  there (written by `awb docs report migrate` or the first change in the console, which copies the drafts in);
  else `presentations/docs-reports/` of the owner's checkout, outside git. One file `DR-NNNN.md` per draft, written
  under a lock, and one folder `DR-NNNN.d/` beside it.
- The file: header lines `key: value` in this order (id, state, category, category_why, doc_type, section, flags,
  repo, form, kb, grade, checked, evidence, page, mirror_commit, page_read, drafted, drafter, version, dup_terms,
  approved, text_sha256, issue, posted, dropped, why), a line `---`, then the issue as it would be posted:
  `title: ...` and one `### Label` block per field of the form of the repository (`.github/ISSUE_TEMPLATE/`). A file
  with the 16 keys of 2026-12-04 still reads; the missing keys take their defaults. States: draft, rework,
  approved, publishing, published, dropped. An approved file whose text no longer has its hash counts as a draft.
- What a draft is (`awb/tcp/docsclass.py`): the category (documentation bug, software bug, feature gap, outdated
  page, unclear; the drafter gives it, the owner may change it), the document type and the section from the page
  path, the flags `out-of-date-apis` (a folder `out-of-date_apis`) and `faq`. Feature gap takes the form Feature
  Demand (or Feature Request), every other category the Bug Report. Unclear is never approved.
- The folder `DR-NNNN.d/`: `v0001.md`, `v0002.md` ... every version of the issue text (0400); `events.jsonl`, every
  action with its time, actor (owner, drafter, command, file, service), state, version and a field `prev` with the
  SHA-256 of the line before it, so a changed or missing line breaks the chain; `checks.json`, the last look at
  GitHub; `.seen-*`, the comments a session was already told about.
- The specification of `draft` and `rewrite` (JSON): page (`<repository>/<document>/source/<path>.rst`), quote or
  `"empty": true`, title, impact, detail, preconditions (optional), reproduce, result, expected, category,
  category_why, dup_terms (up to three terms split by `;`).
- The document URL: `https://docs.otc.t-systems.com` + `otcdocs_doc_link` of the document's `conf.py` + the path of
  the page with `.html`. The documentation website is never fetched.
- The screen of every text of the issue and of a comment: the name check of the register, register and project
  codes, knowledge base, file and draft ids, tenant aliases, 32-digit ids and UUIDs, IPv4 and mail addresses, host
  paths and the folders evidence, presentations, deliverables and notices, lab run ids, the gate classes homepath,
  secret, token, private-key and blocklist, the em-dash. A finding refuses with `field: kind`, never the value.
- The owner status field `docs_reports` (optional, `awb/status_shape.py` docs_reports_ok): `{readable, folder,
  rows}` with rows of id, state, repo, kb, checked, title, url, drafted and file; `GET /api/owner/state` answers it
  (schema OwnerDocsReports) and the owner console and the Knowledge page of the portal list it.

### The review in the owner console

The page `/docs` of the owner host (`awb/tcp/web/owner-docs.html`, linked from the owner page) and four routes of
the materials service (`awb/tcp/web/docs_review.py` over `awb/tcp/docsreview.py`, the owner user, no network):

- `GET /api/owner/docs-reports`: every draft with its state, category, type, section, flags and version, the number
  per state and whether the GitHub helper answers and posts.
- `GET /api/owner/docs-reports/item?id=DR-NNNN[&from=N&to=M]`: one draft in full: the fields of its form, what may
  be done now and why not, every version, every action, the last look at GitHub, the address of the filled form and
  of the duplicate search; with from and to the lines of version N against version M.
- `POST /api/owner/docs-reports/act` `{id, action, ...}` (edit, category, comment and approve need `base`, 400 without it): edit `{fields, base}`, category
  `{category, why, terms, base}`, comment `{comment, base}` (the draft goes to rework, the drafter reads it with `awb docs report rework` and answers
  with `rewrite`), take-back, approve `{base}`, drop `{why}`, restore, check, find, record `{url}`, release,
  prepare. `base` is `{version, sha256}` of what the owner saw; a draft that changed since answers 409.
- `POST /api/owner/docs-reports/publish` `{id, sha256, confirm}`: the second confirmation of a post. `prepare`
  answers with the title and body exactly as they would be posted, the repository, the account and a word good for
  ten minutes, for this draft and this text, in the memory of the service only. `publish` without that word is
  refused.

Only the owner is visible as the one who files an issue (his word of 2026-12-05). The title and the body carry no
trace of the tooling: `docsreport.traces` refuses a model or assistant name, the Workbench or awb, a "generated by"
or co-author line, a draft id, a fact id, a version (`v0002`), a folder of the host, an HTML comment or a tag GitHub
hides or renders, a zero-width or direction character and a footer (a rule or a signature line), each named by
its kind only. Mentions, issue references and links to any host but the documentation and its repositories are refused too.
The draft id, the fact id and the versions stay in the store. The search terms, the line on the category and a
comment get the text screen, the traces and a refusal of the form `owner's word:` (`docsreport.side_screen`); the
rework notice of a session names the draft and the command and never quotes the comment; `awb docs report rework`
shows a comment of the owner only, under a line that calls it data for the rewrite. Every read of GitHub sends the neutral
User-Agent `docs-check`. It runs with the text screen
(`docsreport.final_screen`) at the yes, at an edit, before the dialog of a post and in the helper right before gh;
a text with a trace gets no filled form either.

A post (`awb/tcp/docsgithub.py`): the service screens the text again, writes `publish started` with a ticket and
asks the GitHub helper on `/run/awb-docs-github.sock` (the owner's uid only; a post only for a peer in the
cgroup `/system.slice/awb-materials.service`, so no other process of the owner, a session among them, can ask for
one). The helper reads the draft again,
checks the state, the ticket, the hash and the repository, claims the ticket once and runs `gh api --method POST
repos/opentelekomcloud-docs/REPO/issues` with the title and the body as the account shimoza, and only while
`AWB_DOCS_POST=1` is set on its unit (not part of the seal yet), after the final screen and after `gh api user`
named the account itself (never an app or a bot; gh gets no token from the helper's environment). The issue address goes into the header and the history. A post that surely
failed leaves the draft approved; an unknown outcome leaves it in publishing until the owner records the address
or releases it. Without the helper, publish is refused before anything changes, and the owner opens the filled
form in his browser and records the address of his issue. The look at GitHub (check, find) is a plain read
without a login through the same helper.
