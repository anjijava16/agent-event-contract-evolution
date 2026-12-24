---
name: plan-authoring
description: How to write a plan that independent risk and policy reviewers can check. Use for every new plan and every revision.
---

# Writing a reviewable plan

A reviewer sees only the plan, not your reasoning. Everything they need must be in the steps or the rationale.

## Steps

1. Look up guidelines that match the goal and the context before writing anything.
2. Write 3 to 8 steps. Each names an action, who owns it, and how someone can tell it is done.
3. For any step that changes production, moves data or commits money, add the control that limits the damage:
   a rollback, an approval, a limit or a monitoring check.
4. Put guideline IDs in the rationale next to the step they affect.

## Revisions

1. Call `get_review_history` and read what each reviewer objected to.
2. Change the plan so the objection no longer applies. Rewording is not a fix.
3. If an objection cannot be met, say so in the rationale. Do not hide it.

## Do not

- Invent guideline IDs, owners, dates or approvals that nobody gave you.
- Claim that something has been approved. Only the coordinator decides that.
