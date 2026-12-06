# One layout for both buckets

Decided by the owner on 2026-12-05. It holds for the lab bucket `awb-lab-eu-de` and the owner bucket `awb` (eu-de):
the files of a project are in one place in both.

## Folders

```
<YYYY-MM>/<project-code>/            the month the project was created
    <results, flat>                  every file for the owner, side by side
    in/                              the owner's originals before the intake (the only subfolder)
    _archive/                        older versions and puts fetched 30 days ago
    INDEX.md                         lab bucket only: what the project put, written by the key service
shared/inbox/                        files that belong to no project yet (both buckets)
shared/images/                       vendor images for lab runs (lab bucket)
```

There are no day, task, `out/` or `from-session/` folders any more. `in/` stays apart because it holds material
before the intake: every reader that takes originals (`awb import`, `awb bucket pull`, the console's materials
service) reads `in/` only, and every reader of results (`awb clean fetch`, `awb fetch`) never opens it.
`datasets/` and `reports/` of the owner bucket keep their place.

The month is the one the project started (the created date of its row) and never changes. A row without that date
keeps the one folder of the project the bucket already holds; only the first write of such a project names the month
of that day. A take into `in/` never replaces an original of the same name: the later one gets the German time at the
end, as a document issued again does.

## File names

- Lowercase words by meaning, joined by hyphens: `migration-plan.md`, `sizing.csv`.
- `-de` or `-ru` at the end when the document is German or Russian. English carries no suffix: `offer-de.md`.
- A document issued more than once keeps its first issue plain. Every later issue gets the German time at the end:
  `migration-plan-de-2026-12-05-1815.md`. A second one in the same minute gets `-2`.
- Codes only, never a customer or a person name.

`awb xchg put FILE --kind WORD --lang XX [--as NAME]` builds the name: the stem of `--as` or the kind word, then the
language suffix, then the stamp when the name is taken. `awb bucket put CODE FILE` keeps the file's own name.

## Times

Every time in a name and in stored metadata (INDEX.md) is German time, Europe/Berlin, not UTC.

## The move

`python tools/bucket_relayout.py --dry-run` prints the plan old key -> new key and the counts per bucket.
`--go` copies each object, compares size and etag, writes the mapping to `presentations/bucket-layout/mapping-<stamp>.tsv`
and only then deletes the old keys. It uses the lab key pair of the test tenant (its `lab` entry in the password store, `LAB_ALIAS` of awb/relayout.py) and stops when a bucket
refuses it. Until the move, every reader takes the old paths too (`out/`, `<code>/from-session/`, `inbox/`).
