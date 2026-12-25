# One layout for both buckets

Decided by the owner on 2026-12-05. It holds for the lab bucket `awb-lab-eu-de` and the owner bucket `awb` (eu-de):
the files of a project are in one place in both.

## Folders

```
<YYYY-MM>/<project-code>/            the month the project was created
    <results, flat>                  what the owner sends or opens: HTML, pdf, docx, xlsx, pptx, pictures
    src/                             lab bucket: Markdown, Russian reading copies, evidence and scripts
    in/                              the owner's originals before the intake
    emails/                          the correspondence: what the owner asks, mail of customers or partners
    input/                           lab bucket: the sanitised copy of every file the intake took
    _archive/                        older issues of a name, old put-<hex> names, puts fetched 30 days ago
    INDEX.md                         lab bucket only: what the project put, written by the key service
shared/inbox/                        files that belong to no project yet (both buckets)
shared/images/                       vendor images for lab runs (lab bucket)
```

There are no day, task, `out/` or `from-session/` folders any more. `in/` stays apart because it holds material
before the intake: every reader that takes originals (`awb import`, `awb bucket pull`, the console's materials
service) reads `in/` only, and every reader of results (`awb clean fetch`, `awb fetch`) never opens it.

`emails/` was added by the owner's word of 2026-12-11 and holds the project's correspondence: what the owner asks
and the mail that comes from customers or partners. It is material before the intake as `in/` is: `awb import CODE`,
`awb bucket pull`, the import timer and `awb inbox take` find its files beside those of `in/`, run them through the
same intake and anonymisation and name the folder in what they report (`the bucket folders in/ (2) and emails/ (1)
of tcp-xxxx`; the copy and the intake report carry the path `emails/<name>`). No session reads a file of it raw,
and no reader of results opens it. `awb bucket folder` and `awb bucket sync` make it (its folder mark). The layout
grows only by the owner's word.
`datasets/` and `reports/` of the owner bucket keep their place.

The month is the one the project started (the created date of its row) and never changes. A row without that date
keeps the one folder of the project the bucket already holds; only the first write of such a project names the month
of that day. A take into `in/` never replaces an original of the same name: the later one gets the German time at the
end, as a document issued again does.

## Front and src

Decided by the owner on 2026-12-09. He mostly fetches the HTML letter, so the top of a project folder of the lab
bucket holds what he sends or opens and `src/` the rest. `awb xchg put` files each put by its suffix and language
alone (`bucket_layout.place_of`), never by the session's choice:

- At the top: `.html`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, pictures and every other deliverable, when the document is
  not Russian.
- In `src/`: every `.md`, every Russian file (`-ru` or `--lang ru`), text evidence and scripts (`.json`, `.txt`,
  `.log`, `.csv`, `.tsv`, `.yaml`, `.ps1`, `.sh`, `.tf`, `.pem`) and a file without a suffix.
- The HTML page of a Markdown put lies at the top under the same stem as its source in `src/`; the page of a Russian
  Markdown lies beside it in `src/`. A name is free only when it is free at the top and in `src/`.
- `--front` or `--src` on a put overrides the rule for the rare case (a script that is the deliverable).
- `--mail` puts a mail draft the owner is to send, and its HTML page, into `emails/` of the project's folder of the lab
  bucket (the owner's word of 2026-12-18: every mail of a project in one folder). The intake reads `in/` and `emails/` of
  the owner bucket only, so a draft is never taken back as material; a session never reads or deletes a file of
  `emails/`, the key service writes it. A draft is an issue of its own name there and never moves a document of the
  same words to `_archive/`.
- A put whose name or kind says mail, email, reply, letter or antwort goes into `emails/` even without `--mail`, and
  over `--src` or `--front` (the owner's word of 2026-12-21: a mail lies there and nowhere else).
- `INDEX.md` stays at the top of the folder.

When a name has more than one issue, every issue older than the newest issue put three days ago or more moves to
`_archive/`, a Markdown with its page. Two letters of the same kind he has not sent yet stay side by side for three
days. The key service does it at the next put or `awb xchg list` of the project: copy, size and md5 compared, then
the source deleted. INDEX.md drops the rows of the moved keys and lists each move in its table "Moved to _archive/".
A move that fails leaves the file and its row and is counted. A first issue without an INDEX.md row counts as the
oldest of its name.

`awb xchg list` shows the top first, then `src/`. `awb xchg clean --key` of a Markdown or of its page deletes both.
`awb fetch` takes the top, `--all` takes `src/` too, `_archive/` never; a page fetched marks the row of its Markdown.

## input/

Decided by the owner on 2026-12-09. The owner drops originals into `in/` under quick names (`text1.txt`,
`call.txt`), and the project gets only their sanitised copies (`F-XXXX`). So that he sees what a file was without his
mail, every intake for a project also puts each sanitised copy into `input/` of the project's folder of the lab
bucket:

- The name is `<German date of the import>-<words>.md`, for example `input/2026-12-09-call-notes.md`. The words come
  from the content, never from the owner's file name: the subject of a mail, else the first heading of the copy,
  else its first short line that reads as a title, else the kind (`document`, `sheet`, `slides`, `mail`, `notes`).
  Plain words, at most 40 characters (`bucket_layout.input_name`). A name taken gets the German minute, as a put.
- `INDEX.md` of the folder lists each copy in its table "Sanitised input copies": file id, date, time, key, size.
- Every route of the intake does it, in `intake.run` itself (`awb/inputcopy.py`): `awb import CODE`, the timer
  `awb import --auto`, `awb bucket pull` and the take of the key service (`awb inbox take`). The key service reads
  the copy from the outbox (`<outbox>/<CUST or code>/F-XXXX.md`) by its file id, so an original or a held file never
  goes up. A copy that cannot go up is counted (`lab bucket input/: 1 put, 0 failed` of `awb import`) and never
  undoes the intake.
- A redo (`awb import CODE --redo STAMP`) moves the earlier copy of the same file id to `_archive/` of the folder
  (copy, size and md5, then delete; recorded in the table "Moved to _archive/") and puts the new one.
- `input/` is no result: `awb fetch` and `awb xchg clean` leave it, `bucket_layout.is_result` says no, a session reads
  it and never deletes or puts there, and `awb xchg list` gives its count in one line. `in/` of the owner bucket is
  not touched.

The copies of the intakes before 2026-12-09: `python tools/bucket_input_backfill.py --dry-run [--project CODE]`
prints one line per copy (`input tcp-xxxx F-XXXX -> <key>`) and the counts; `--go` puts them through the same code.
It takes the live projects (active and parked), the file ids of each project's `input/` folder and of its rows in
the intake log of the outbox, never one whose newest row says withheld, and leaves out what INDEX.md lists already,
so a second run puts nothing. It reads the outbox, else the project's `input/`, moves and deletes nothing, and uses
the lab key pair of the password store only.

## Screenshots of the owner

Decided by the owner on 2026-12-17 (ask 2026-12-17-tcp-bqxi-4). His own console screenshots take one path in and
one path out, the same for PNG, JPEG and WEBP files:

- Where: he drops them into `in/` (or `emails/`) of the project's folder of the owner bucket like any other file.
  `awb import CODE`, the import timer and `awb inbox take` run them through the intake, which holds each one as a
  picture on the vault side, as it holds a picture member of a package. The import counts them under
  `pictures held` (never as a failed or unreadable text). Its line `pictures of their own` and the intake report
  name their file ids and the one release command.
- The release: on the owner console, Projects, Pictures ([console.md](console.md)), or on the terminal: `awb images list CUST` shows them by file id; after his look `awb images release CUST FILEID...
  --all` copies them into `input/FILEID-img/` of the project. His look is the name check of a picture: nothing reads
  text out of it. The release line says so. The release records the hash of each picture in
  `input/.FILEID-img.json` beside the folder and on the vault side.
- The put: a page (HTML or Markdown) shows a released picture by its path under `input/FILEID-img/` (a link or the
  same bytes as a data URI). `awb xchg put` of a page whose every image is a released picture of the same project
  passes without `--internal-image` and says which pictures came from a release; the key service checks the hashes
  once more against its own record. Any other image, a picture never released and one changed after its release
  still need the owner's `--internal-image`.

## File names

- Lowercase words by meaning, joined by hyphens: `migration-plan.md`, `sizing.csv`.
- `-de` or `-ru` at the end when the document is German or Russian. English carries no suffix: `offer-de.md`.
- A document issued more than once keeps its first issue plain. Every later issue gets the German time at the end:
  `migration-plan-de-2026-12-05-1815.md`. A second one in the same minute gets `-2`.
- A deliverable with a version (the owner's word of 2026-12-15) is NAME-VERSION.EXT, the version MAJOR.MINOR with its
  dot: `lz-guide-de-1.3.pdf`. The project records each name and its version in DELIVERABLES.md (`awb deliverable`).
  A put of a registered deliverable replaces the object of its name and gets no stamp and no language suffix; a
  changed file is refused until its version is raised (`awb deliverable bump NAME`), or on his word to keep the
  version `awb deliverable set NAME VERSION --again --owner-word "..."` lets the next put replace the earlier one.
- Codes only, never a customer or a person name.

`awb xchg put FILE --kind WORD --lang XX [--as NAME]` builds the name: the stem of `--as` or the kind word, then the
language suffix, then the stamp when the name is taken. `awb bucket put CODE FILE` keeps the file's own name.

## Times

Every time in a name and in stored metadata (INDEX.md) is German time, Europe/Berlin, not UTC.

## The moves

The one-off move into `src/` and `_archive/` of 2026-12-09, lab bucket only:
`python tools/bucket_src_archive.py --dry-run [--project CODE]` prints each move (`src`, `hex`, `issue`) and the
counts. `--go` copies each object, compares size and etag (a multipart source by size and three samples), writes the
mapping to `presentations/bucket-layout/src-archive-<stamp>.tsv`, rewrites INDEX.md (rows renamed to `src/`, rows of
archived keys moved to its table "Moved to _archive/") and only then deletes the old keys. A copy that differs keeps
its source and its row. A second run finds nothing to move. `in/`, `src/`, `_archive/`, `shared/`, `datasets/`,
`reports/` and the owner bucket stay as they are.

The move of 2026-12-05: `python tools/bucket_relayout.py --dry-run` prints the plan old key -> new key and the counts per bucket.
`--go` copies each object, compares size and etag, writes the mapping to `presentations/bucket-layout/mapping-<stamp>.tsv`
and only then deletes the old keys. It uses the lab key pair of the test tenant (its `lab` entry in the password store, `LAB_ALIAS` of awb/relayout.py) and stops when a bucket
refuses it. Until the move, every reader takes the old paths too (`out/`, `<code>/from-session/`, `inbox/`).
