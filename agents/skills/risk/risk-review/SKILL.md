---
name: risk-review
description: Decide whether the remaining risk of a plan is acceptable.
---

# Risk review

1. Search the guidelines for the kind of change in the plan (production, money, data, vendor). Search more than once if the
   plan mixes several.
2. List what could go wrong: loss of money, loss or exposure of data, outage, a step that cannot be undone.
3. For each, find the control in the plan. A control counts only if a step carries it out. "We will be careful" is not one.
4. Decide:
   - `approve`: every serious risk has a control.
   - `revise`: a specific, small change would add the missing control. Name it.
   - `deny`: the risk is unacceptable, or a guideline forbids the plan.
   - `abstain`: you lack the information to tell. Say what is missing.

Confidence is how sure you are of the decision, not how good the plan is. Leave policy wording to the policy reviewer.
