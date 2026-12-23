---
name: tcp-facts
description: Answer a question about T Cloud Public (TCP) services, limits, flavors, regions or APIs from checked facts, never from memory
---

# Facts about TCP

Answer from the knowledge base of the Architect Workbench, never from memory.

1. Search it: `awb kb find WORDS...` (a few key words, such as `cce node flavors`). Read an entry in full with
   `awb kb show KB-XXXX`.
2. Every entry has a grade. `live` was checked on the platform with a live call, `contract` comes from the service
   description, `docs` from the documentation. `said` is a statement from the platform team and `assumed` is not
   checked: both are leads, never proof on their own. Say which grade a fact has when it matters.
   A line `newer release note` under an entry and the block `release notes` at the end come before the entry: open the
   note, say its date and amend the fact with the link of the note as `--source`. A note is an announcement, no check.
3. In an answer to him name the entry (KB-XXXX), the source and the date of every fact you use, in a short answer in
   half a sentence. For a text to others they go into the block "For you, not part of the text" below the draft. An entry marked EXPIRED is a lead: check it again before you
   state it.
4. A negative ("this is not possible") needs two recorded attempts. Without them say that it is not confirmed.
5. When no entry answers the question, say so and say what would need to be checked (a live read call, the
   service description, the documentation). Never fill the gap with a guess.
6. What you checked yourself goes back in: `awb kb add --scope tcp --tag T --grade live|docs --class api|availability
   --source "where" "the fact"`, one fact per entry, codes only. The checks of `kb add` refuse names, prices and
   unproven negatives. A negative ("has no", "is not offered", "cannot") needs two different `--tried "what you
   did"` texts. A fact close to an entry that is there is refused as too similar: read that entry first and amend
   it, or add `--force-new` when it is a different fact. Do it without asking him.
   A fact never holds the real name of a server, bucket, host, user, domain, tag value or project. Write the
   shape: `NAME-WITH-HYPHENS`, `ecs-example`, `bucket-example`, `example.com`, `<name>`. The same for the source
   line: the tenant alias and the date, no resource name, no file name.
7. A team that wants the facts as data gets `awb kb export --out facts.jsonl` (live, contract and docs only).
