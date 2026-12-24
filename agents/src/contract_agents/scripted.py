"""Fixed rules used when no model is configured. Events carry decisionMode=SCRIPTED so they can never be
mistaken for model output in an evaluation."""

from .schemas import PlanDraft, ReviewDraft


def plan(state: dict) -> PlanDraft:
    steps = [
        "Confirm scope and owner",
        "Collect required evidence",
        "Execute with a tested rollback",
        "Monitor",
    ]
    steps += [f"Resolve reviewer objection: {r}" for f in state.get("feedback", []) for r in f["reasons"]]
    return PlanDraft(steps=steps[:12], rationale=f"Standard controlled plan for: {state['goal']}"[:1500])


def review(role: str, plan: dict) -> ReviewDraft:
    context = plan.get("context", {})
    if role == "risk":
        try:
            score = float(context.get("risk_score", "0.1"))
        except ValueError:
            return ReviewDraft(decision="abstain", confidence=0, summary="risk_score is not a number")
        if score > 0.7:
            return ReviewDraft(decision="deny", confidence=0.95, summary=f"risk_score {score} exceeds 0.7")
    elif context.get("data_class") == "restricted" and not context.get("data_owner"):
        return ReviewDraft(
            decision="deny",
            confidence=0.95,
            summary="Restricted data without an owner",
            evidence_refs=["SEC-01"],
        )
    return ReviewDraft(decision="approve", confidence=0.92, summary="Scripted rules found no objection")
