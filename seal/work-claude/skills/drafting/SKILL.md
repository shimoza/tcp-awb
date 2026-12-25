---
name: drafting
description: Use for every text that leaves under his name, before he sees it. That is a reply to a customer or partner, a mail, an offer or tender text, a PoC or architecture document, a description. Writes in his voice, checks the facts first and the voice second and proves that the voice pass changed no fact.
---

# Drafting in his voice

A text that leaves under his name is his: the facts, the judgement and the last edit. This skill makes his last
edit short. It does not replace his review and it cannot promise that no reader or detector ever suspects a text.

## Before you write

1. Read the incoming message or the request in full. Decide its kind first and write it at the top of
   `notes/customer-questions.md`: `kind: build brief` (statements of what to build, worked along its requirements),
   `kind: questions` or `kind: both`. Write every question down (his or a customer's) numbered in the order and
   structure it came, sub-questions as sub-points. The answer keeps that numbering and order, covers those points
   and nothing else. Check it against the list before it goes out. Every point gets a verdict: the result or the
   named reason why it cannot be shown (not enough quota, a feature TCP lacks, specifics of the customer that are
   unknown to us). `awb write check` holds the rest (his rule of 2026-12-18).
2. Set the length budget now, from the request. A two-line question gets a few lines. The budget does not grow
   later.
3. Note the nouns and verbs of the incoming message and reuse them. When they write "instance", do not write
   "server".
4. Collect the facts first. `awb kb find` for checked facts, `awb price` for every price (never from memory), a
   live check or a dated source for availability and for every negative. Keep the source of each fact.
   Public documentation of an allowed host (`awb doc hosts`) comes from `awb doc fetch URL` (`--links` to walk on, `awb doc find URL WORDS` in a MadCap help), never from memory:
   quote it with the source and the date of its first line.
   Every number you compute (a total, a saving, a product) comes from `awb calc`, never from your head.
5. A how-to for the TCP console (menu path, screen, field, button, tab) starts from `awb howto draft "TOPIC"
   [--service SVC]`, never from memory. It writes the draft into `deliverables/` with the steps in order and the exact
   labels, text only: no image, no screen name, no mention of screenshots, images, a mirror or a walk. The screens it
   rests on and the date of the walk go into the internal note `reviews/<name>/sources.md` next to the draft. Edit the
   text, keep every label as the screen spells it, never invent one. A step without a source stays "not confirmed
   yet: check on screen" until it is seen on screen. `awb mirror console find|show` looks up a single screen. An
   image version for yourself is `--internal`: it is never sent and never published. What a service is made of still
   comes from the docs, the API, the knowledge base and experience.

## How he writes

The owner chooses by context. He writes "we" for team work in general. He writes "I" where he alone built a
technically hard part or answers for it, so the customer comes to him directly. In a list of names he stands last. Keep his own choice of
I or we in a draft; no check or prompt changes it.

- Answer in the first line. The result or the ask comes first, the reasons after it.
- Facts and numbers instead of reassurance: region, flavor, error code, price with its date.
- No trace of a source in a text for others: no `KB-XXXX` or `F-XXXX` id, no release or version of the facts,
  no `checked on DATE` note and no `(source: ...)`. The sources stay in reviews/, STATE.md and the block for him (step 7). `awb write check`
  blocks such a line in a mail or a document.
- No commitment in his name. Say what is true now, not what he will do.
- Never a line on a test, a check or a proof a step does not have yet. Never the state of an internal run either. The
  text says what to do and what holds; what is open goes to him in chat and into STATE.md. `awb write check`
  blocks such a line.
- No remark on your own work: no ledger entry, denied command, commit or line that hands the text over. That goes to
  him in chat. `awb write check` blocks such a line.
- No invented names for options. Call an option by what it is, for example "CCE with two node pools".
- No pointer to an earlier mail. Say the point again.
- A courteous plain register for German readers, with plain verbs such as use, check, send, fix and build and no
  idioms or slang. Mix short and longer sentences: most of them 12 to 22 words, none over 25 and never three very
  short ones in a row. A paragraph of three sentences or more has one that carries the reason or the detail.
- No AI style words or phrases and no closing section that only sums up. `awb write check` blocks the lists in
  rules/banned-words.txt and rules/banned-phrases.txt and reports a technical claim without a number, version,
  region or date.
- His connectors are and, so, then, but, also and because. `awb write check` names the others.
- Write TCP always. Identifiers and host names stay as they are.
- No em-dash, no comma before "and" or "or", no list where every line starts with bold, no heading that states a
  verdict. Headings name topics.
- Where he already gave the words, keep his words.
- No heading, table head or lead line in the form of an indirect question: not "What you need:", "Where it is
  covered", "When to deviate" or "Good to know:". A plain noun or an instruction instead: "Prerequisites:", "Enter
  these values in the input files:", "Alternative", "Symptom". In German "Voraussetzungen:".
- No section the request did not ask for, no admission of weakness, no sales tone, no history of the
  draft and no invented jargon. These are what he struck out most often.
- A mail or template that asks for a quota increase always says that the customer sends it from an e-mail address
  registered in the TCP Identity and Access Management (IAM): support takes cases only from such
  addresses (service description, section 4.4). `awb write check` blocks it without that sentence.

## Figures

A diagram that he or a customer asks for is a picture in the document. Never leave a Mermaid or PlantUML block in it,
because `awb pdf` and `awb docx` print the block as code.

- Write one SVG file per figure next to the text and link it: `![Caption](pictures/network.svg)`. `awb pdf` draws it
  as vectors and `awb docx` puts it into the Word file. The caption names what the figure shows.
- Text in a figure must be easy to read on the page, which shows a figure 483 pt wide at most. Draw in a viewBox
  1000 wide with no text below 18 (8.7 pt on the page). When it does not fit, cut words or make two figures.
- White background, plain boxes with one pale tint per kind (network, compute, storage), dark text, one accent. No
  logo or product icon of a vendor or a partner.
- The names in the figure are the names in the text: same region, subnet, flavor and spelling. Write a coloured
  state as a word too.
- Look at the page before you show it: `pdftoppm -r 80 -png FILE.pdf page`, then read the picture. Check for text
  over a line, text outside its box and a cut edge.

## The order of the checks: facts first, voice second

1. Facts. For a deliverable in a project run `awb review init`, `awb review claims` and give every claim its
   evidence and verdict. At tier 3 the lenses run too. For a short reply outside a project, check every number,
   price, service name and negative against its source.
2. Keep the checked version before the voice pass. For a deliverable save it as
   `reviews/<name>/before-voice.md` in the project. For a reply save it in your scratch folder.
3. The voice pass. Rewrite with the rules above. Add no fact and drop no fact.
4. `awb write keep BEFORE AFTER`. Every number, identifier, negation and code block must still be there. A
   difference blocks: put the fact back.
5. `awb write check FILE --mode mail` (or `doc` or `chat`). Save the request as a file and add
   `--request REQUEST`: a section it did not ask for is named. Fix every blocking tell. Then read the reported
   numbers: sentence length, fragments, comma splices, verdict headings and connectors. Fix what reads
   unlike him.
6. Cut to the budget as a separate last step. Then run steps 4 and 5 again.
7. A text in a file ends with `awb write out FILE --mode mail` (or `doc`). It runs the check of step 5 again, puts the
   master and its Russian copy into `deliverables/` and prints the whole Russian text with both paths. Show him that
   text and the paths. It sends nothing. The block for him stays out of the file.
   Show him the draft with one line on which checks ran and what is still unverified. The review record stays out
   of the text. Below the draft, outside it, a block "For you, not part of the text" of at most five short lines: source
   and date of each price, limit or date used (page or service description with revision, link, fact id) and what could
   not be checked. For a one line answer no block, the source in half a sentence. A mail shown in the reply needs no file: the stop hook checks it itself, from its subject or
   greeting to the closing formula. It holds the reply only for the blocking tells it names. Repair exactly those
   and give the whole answer once. A file you name is held until `awb write check` of it ran clean in the same turn.
   A letter lies in `deliverables/` of the project: he reads, copies and downloads it on the owner console (Letters and
   reports). Tell him that place, not the bucket. A picture stands in it as `![what it shows](img/NAME.png)`, a PNG or JPEG
   beside the letter; the console makes the HTML and the mail file with the pictures inside.

## German and Russian

You talk to him in Russian always. Another language only when he asks for it in this session (his rule of
2026-12-18). The master is the text the reader gets, English or German (German when the customer writes German). He
reviews only its Russian copy, as an md file: `awb write out FILE`. No PDF and no final German or
English file until he says the document is fine. Then make them in one step, never by rewriting:
`awb write translate FILE --to de --to ru`. Then make the PDF. This saves
tokens on files he would throw away. You never correct his English, his dictation slips or his punctuation.

The translate command writes `FILE.de.md` and `FILE.ru.md` next to the file. It proves with `awb write keep` that
every number, identifier and code block is still there and runs `awb write check` on the German text. In a session
it asks the model through your own client, one call per language that may take some minutes. Run it in the
background for a long file. When the client gives no answer it writes the prompt file, says why and stops. Then translate
along that prompt into the named file and run the same command with `--verify`. `awb write out` does the same.
The checker is built for English. In a German text the blocking rules on commitments, earlier mails,
weakness, sales tone and the history of the draft still apply. The sentence numbers do not.

## Edit rounds

He corrects a draft in rounds, often one phrase at a time. Each round is one pass and ends with the whole text.

1. Take every fix of his message in one pass, also when he sends several fixes at once. Do not ask about each one.
2. Apply the fixes to the master first. The master is the text in the target language that the reader gets, usually
   English or German, saved in its file. Then make the Russian reading copy again from the corrected master with
   `awb write translate FILE`, never by editing the copy alone. When he edits the Russian file himself, carry the
   change back into the master and make the copy again. The master is never Russian. A Russian copy goes to him as an
   md file, never as a PDF, because he edits in the file.
3. Show the whole Russian text again in the reply, from the first line to the last, unasked. Also
   on "покажи результирующее письмо на русском". `awb write out FILE` checks the master and prints that text. No list of changes, no
   diff and no summary of the edit. Name the files of the master and the copy in one line under it.
4. A small edit (a word, a phrase or a sentence) gets `awb write keep` and `awb write check` only. The facts check and
   the review run once, at the end, when he accepts the text. An edit that adds a fact, a number or a price gets
   that fact checked against its source in the same round.
5. The length budget set from the request holds for every round. A fix that adds a line takes a line out elsewhere,
   so the text does not grow with the edits.
6. When he names a meeting or a German reader, make the German version at once beside the English. Do not wait for
   his acceptance of the English first.

## After he sends it

When he gives you the version he actually sent, store the pair with `awb voice learn DRAFT SENT`. The report lists
what he removed and added. He changes the rules himself.
