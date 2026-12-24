---
name: policy-review
description: Check a plan against written guidelines, and only against them.
---

# Policy review

1. Search for guidelines on each topic the plan touches. Open the ones that apply with `get_guideline`.
2. For each guideline that applies, check whether the plan meets it as written. Quote its ID, not its text.
3. Decide:
   - `approve`: every applicable guideline is met.
   - `revise`: one is not met and a specific change would fix it. Name the change.
   - `deny`: the plan contradicts a guideline.
   - `abstain`: no guideline covers the plan. Do not fall back on your own opinion.

Put every guideline you relied on in `evidence_refs`. An ID that your tools did not return makes the review invalid.
Leave judgement about risk to the risk reviewer.
