from typing import Literal

from pydantic import BaseModel, Field


class PlanDraft(BaseModel):
    """A bounded plan for the goal. A proposal only; it authorises nothing."""

    steps: list[str] = Field(min_length=1, max_length=12, description="Concrete ordered steps.")
    rationale: str = Field(min_length=1, max_length=1500, description="Why this plan meets the goal.")


class ReviewDraft(BaseModel):
    """An independent review of one plan revision."""

    decision: Literal["approve", "deny", "revise", "abstain"]
    confidence: float = Field(ge=0, le=1, description="Confidence in this decision, from 0 to 1.")
    summary: str = Field(min_length=1, max_length=1500, description="Short justification for the record.")
    evidence_refs: list[str] = Field(default_factory=list, max_length=20)
