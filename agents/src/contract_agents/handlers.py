"""Maps incoming events to outgoing events. No Kafka code here, which keeps the agents testable."""

import time
import uuid
from collections.abc import Callable

from langgraph.checkpoint.base import BaseCheckpointSaver

from . import scripted
from .contracts import OUTCOME, PLAN, REQUESTS, REVIEW, OutEvent
from .graphs import draft_plan, planner_graph, prompt_version, review_plan
from .recording import Recorder
from .runtime import AgentRuntime
from .schemas import PlanDraft, ReviewDraft
from .settings import Settings

Handler = Callable[[str, dict], list[OutEvent]]
_NAMESPACE = uuid.UUID("5b0f9c0e-6d0f-4f39-9d5c-2c4c4b1c7a10")
_V3 = {"approve": "approved", "deny": "rejected", "revise": "revision_requested", "abstain": "abstained"}


def stable_id(*parts: object) -> str:
    """Reprocessing an input yields the same event ID, so consumers can drop the repeat."""
    return str(uuid.uuid5(_NAMESPACE, "\x1f".join(map(str, parts))))


class Decisions:
    """Where a structured decision comes from: fixed rules, a live agent, or the recording of a live agent."""

    def __init__(self, s: Settings, runtime: AgentRuntime):
        self._s, self._runtime = s, runtime
        self._recorder = Recorder(s.recordings_dir)
        self._prompt = prompt_version(s)

    def provenance(self) -> dict:
        model = "none" if self._s.decision_mode == "SCRIPTED" else self._runtime.main_model_id
        return {"modelId": model, "promptVersion": self._prompt, "decisionMode": self._s.decision_mode}

    def get(self, identity: dict, schema, rules: Callable, live: Callable):
        if self._s.decision_mode == "SCRIPTED":
            return rules()
        # Model, prompt and skills are part of the key: a recording never stands in for a different agent.
        key = {"role": self._s.agent_role, "models": self._runtime.describe(), "prompt": self._prompt, **identity}
        if self._s.decision_mode == "RECORDED":
            return schema.model_validate(self._recorder.load(key))
        result = live()
        self._recorder.save(key, result.model_dump())
        return result


def review_on_the_wire(draft: ReviewDraft, version: int) -> dict:
    """The semantic difference between contract versions, from the writer's side."""
    body: dict = {
        "schemaVersion": version,
        "decision": _V3[draft.decision] if version == 3 else draft.decision,
        "confidence": draft.confidence if version == 1 else draft.confidence * 100,
        "summary": draft.summary,
    }
    if version >= 2:
        body["evidenceRefs"] = draft.evidence_refs
    if version >= 3:
        body["policyVersion"] = None
    return body


def planner_handlers(s: Settings, runtime: AgentRuntime, checkpointer: BaseCheckpointSaver) -> dict[str, Handler]:
    decisions = Decisions(s, runtime)

    def draft(state: dict) -> PlanDraft:
        identity = {k: state.get(k) for k in ("goal", "context", "feedback")}
        return decisions.get(
            identity, PlanDraft, lambda: scripted.plan(state), lambda: runtime.run(draft_plan, runtime, s, state)
        )

    graph = planner_graph(draft, checkpointer)

    def emit(task_id: str, revision: int, cause: str, update: dict) -> list[OutEvent]:
        # The checkpoint keeps the goal and objections between the request and later revisions.
        state = graph.invoke(update, {"configurable": {"thread_id": task_id}})
        value = {
            "eventId": stable_id("plan", task_id, revision, cause),
            "source": "agent://planner",
            "schemaVersion": 1,
            "taskId": task_id,
            "planRevision": revision,
            "causationId": cause,
            "goal": state["goal"],
            "context": state["context"],
            "steps": state["draft"]["steps"],
            "rationale": state["draft"]["rationale"],
            "occurredAt": int(time.time() * 1000),
            **decisions.provenance(),
        }
        return [OutEvent(PLAN, task_id, "task.plan.v1", value)]

    def on_request(key: str, event: dict) -> list[OutEvent]:
        update = {"task_id": key, "goal": event["goal"], "context": event["context"]}
        return emit(key, 1, event["eventId"], update)

    def on_outcome(key: str, event: dict) -> list[OutEvent]:
        if event["outcome"] != "REVISION_REQUIRED":
            return []
        feedback = {"revision": event["planRevision"], "reasons": event["reasons"]}
        return emit(key, event["planRevision"] + 1, event["eventId"], {"task_id": key, "feedback": [feedback]})

    return {REQUESTS: on_request, OUTCOME: on_outcome}


def reviewer_handlers(s: Settings, runtime: AgentRuntime) -> dict[str, Handler]:
    role, decisions = s.agent_role, Decisions(s, runtime)

    def assess(plan: dict) -> ReviewDraft:
        return decisions.get(
            {"plan": plan},
            ReviewDraft,
            lambda: scripted.review(role, plan),
            lambda: runtime.run(review_plan, runtime, s, plan),
        )

    def on_plan(key: str, event: dict) -> list[OutEvent]:
        if event["schemaVersion"] != 1:
            raise ValueError(f"unsupported plan version {event['schemaVersion']}")
        content = {k: event[k] for k in ("goal", "steps", "context", "rationale")}
        value = {
            "eventId": stable_id("review", role, event["eventId"], s.review_schema_version),
            "source": f"agent://{role}-review",
            "taskId": event["taskId"],
            "planRevision": event["planRevision"],
            "causationId": event["eventId"],
            "agentRole": role,
            "occurredAt": int(time.time() * 1000),
            **review_on_the_wire(assess(content), s.review_schema_version),
            **decisions.provenance(),
        }
        return [OutEvent(REVIEW, key, f"task.review.v{s.review_schema_version}", value)]

    return {PLAN: on_plan}


def build_handlers(s: Settings, runtime: AgentRuntime, checkpointer: BaseCheckpointSaver) -> dict[str, Handler]:
    return planner_handlers(s, runtime, checkpointer) if s.agent_role == "planner" else reviewer_handlers(s, runtime)
