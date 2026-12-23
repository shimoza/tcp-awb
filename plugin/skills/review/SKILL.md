---
name: review
description: Review a deliverable (architecture, migration concept, offer text, customer answer) when he asks for a review ('ревью')
---

# Review before a deliverable leaves

A deliverable lives under `deliverables/` of a Workbench project. For an answer to questions the review checks it against `notes/customer-questions.md`: the same
numbering and order, every question answered with a verdict (tested with its result, or not testable for a named reason), never
"not tested". A review runs only on his word ('ревью'); a put never
waits for it and never asks for a record.

1. Set the contract first: `awb review init deliverables/FILE --request REQUEST.md [--tier N] --budget WORDS`. A deliverable
   takes the review tier of its project (`- review-tier:` of SCOPE.md, 3 unless he set it); only he raises it for a file.
   A text for a customer or a partner is not reviewed below the tier of its project. The budget is set from the request and does not grow later.
2. List every checkable statement with its evidence: `awb review claims deliverables/FILE`, then fill evidence and
   verdict in `reviews/FILE/claims.tsv`. Facts come from `awb kb find`, prices from `awb price`. A claim with a
   newer release note under its fact is not proven until the note is read. A computed number
   (a total, a sum, a saving, 20 x 8) needs its calculation: run `awb calc` and give `calc:K-N` as evidence.
3. Run the level-0 checks: `awb review l0 deliverables/FILE` (style, names, budget, claims with evidence) and
   `awb write check deliverables/FILE`.
4. Build the review packet: `awb review packet deliverables/FILE`. It holds the text, the request, the claim list
   without your verdicts and the level-0 result. Give no account of your own work; a note (`--summary`) is at most
   2000 characters. Above 60,000 tokens it refuses: split the deliverable and review each part.
5. For tier 3, run the lenses (the source platform, the target platform, the partner who sells and supports it and
   a fidelity pass for invented facts, contradictions and a misread question): Workflow with scriptPath
   `/opt/tcp-awb/src/workflows/review.js`, then `/opt/tcp-awb/src/workflows/request-check.js`, both with the
   packet id in `packet`. Apply the findings by rewriting the answer from the original question, never by patching
   it, then build the packet and run the review again: a finding closes when the new run no longer finds it, never
   by editing a lens file.
6. Record the result: `awb review pass deliverables/FILE`. `awb review status` shows every deliverable's state.
