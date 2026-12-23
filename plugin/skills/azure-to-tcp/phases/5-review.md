# Phase 5: review

Orchestrator: review `deliverables/migration-plan.md` like every text that leaves the project. A review runs only on
his word ("ревью" or "review"): ask for it in one line and stop here until he gives it; the gate stays closed.

1. `awb review init deliverables/migration-plan.md --request REQUEST.md --tier 3 --budget WORDS`.
2. `awb review claims deliverables/migration-plan.md`, then fill the evidence: `calc:K-N` for every total,
   `kb:KB-XXXX` or a file for every TCP fact, the artifacts of the migration for flavors and row ids.
3. `awb review packet deliverables/migration-plan.md` (a plan above 60,000 tokens is refused: split it), then the
   lenses of the review skill with the packet id (source platform Azure or VMware, target platform TCP, the partner, fidelity). Apply the
   findings by rewriting the plan from the request, then `awb review pass`.

The gate passes when the review record of the plan is valid.
