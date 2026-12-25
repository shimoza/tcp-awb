---
name: exchange
description: Take a file the owner dropped into an inbox into the project and put a result of the project back for him to fetch in the OBS console
---

# Files in and out

The owner drops files into an inbox in the OBS console and describes one in his prompt ("the offer from yesterday").

1. Take only the file he describes: `awb inbox take HIS WORDS` (none or several match: pick or ask, then `--id ID`). From the lab inbox you get the file after the name check;
   from the owner inbox you get only the sanitised copies of his intake, never the original. The key service also puts
   each copy into `input/` of the project's folder of the lab bucket, named by its content; never put or delete there. A held file stays
   where it is and the owner gets a mail: tell him in one line and go on.
2. Mail of the project (what he asks, mail of customers or partners) lies in `emails/` of the project's folder, beside `in/`: `awb inbox take the emails` (or his words, or `--id ID`) takes it through the intake like a file of `in/`; you get only the sanitised copies, never the mail itself, and the answer names the folder.
3. A project without a customer takes nothing from the owner inbox; `--customer CUST-XXXX` only has to agree with the customer of the project's grant.
4. A file from or about a customer that reached you through the lab inbox: stop, tell him, keep it out of git
   and ask him to drop it into the owner inbox.
5. Name a deliverable by meaning in lowercase words joined by hyphens, `-de` or `-ru` for German or Russian, from the start (`mapping-de.md`); the
   review commands propose one. Results go out with `awb xchg put FILE` into `<YYYY-MM>/<code>/` of the lab bucket (name by meaning, `-de`/`-ru`). The put files it: what he sends lies at the top, Markdown, Russian copies and evidence in `src/`, an older issue of the name goes to `_archive/` after three days; say the `get it:` line of the HTML. A mail he is to send (to a customer, a partner or anyone) is not put: it lies in `deliverables/` and he reads, copies and downloads it on the owner console (Letters and reports), with its pictures (`![what it shows](img/NAME.png)` beside it). Only when he asks for a copy in the bucket: `--mail`, which files it and its page into `emails/`. Codes only
   for customers; logs of our own lab runs keep their ids. An image only with `--image --reason "what it shows, checked for names"`, a
   console image never. A put never waits for a review and replaces only secrets.
6. `awb xchg list` shows what you put; `awb inbox list` shows the lab inbox. `awb xchg clean CODE --key KEY [--key KEY ...] --dry-run|--go` deletes single puts (the key as the list shows it, or relative to the project's folder, `notes.md`; a Markdown and its page go together); without `--key` it deletes everything you put.
