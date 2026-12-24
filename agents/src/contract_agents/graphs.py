"""LangGraph workflows. The planner is a Deep Agent with sub-agents; each reviewer is a bounded tool-using agent."""

import json
import re
from typing import Annotated, TypedDict

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend
from deepagents.middleware.filesystem import FilesystemPermission
from langchain.agents import create_agent
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain.agents.structured_output import StructuredOutputError, ToolStrategy
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from .prompts import CRITIC, PLANNER, RESEARCHER, REVIEWER
from .runtime import AgentRuntime
from .schemas import PlanDraft, ReviewDraft
from .settings import Settings
from .skills import fingerprint, load_skills

MAX_ATTEMPTS = 2
_EVIDENCE_ID = re.compile(r'"id"\s*:\s*"([^"]+)"')


def data_block(value: object) -> str:
    # Angle brackets are escaped so event content cannot close the <data> block.
    text = json.dumps(value, sort_keys=True, ensure_ascii=False).replace("<", "\\u003c")
    return f"<data>{text}</data>"


def prompt_version(s: Settings) -> str:
    skills = [x.body for x in load_skills(s.skills_dir / s.agent_role)]
    prompts = [PLANNER, RESEARCHER, CRITIC] if s.agent_role == "planner" else [REVIEWER[s.agent_role]]
    return f"{s.agent_role}@{fingerprint(*prompts, *skills)}"


# ---- planner -----------------------------------------------------------------------------------------


def _append(left: list, right: list) -> list:
    # Redelivery re-runs a node with the same feedback; keep one copy.
    return left + [x for x in right if x not in left]


class PlannerState(TypedDict, total=False):
    task_id: str
    goal: str
    context: dict[str, str]
    feedback: Annotated[list[dict], _append]
    draft: dict


def planner_graph(draft, checkpointer: BaseCheckpointSaver):
    """State is checkpointed per task, so a revision sees the goal and all earlier objections."""

    def write(state: PlannerState) -> PlannerState:
        if not state.get("goal"):
            raise ValueError(f"no planning state for task {state.get('task_id')}")
        return {"draft": draft(state).model_dump()}

    graph = StateGraph(PlannerState)
    graph.add_node("draft_plan", write)
    graph.add_edge(START, "draft_plan")
    graph.add_edge("draft_plan", END)
    return graph.compile(checkpointer=checkpointer, name="planner")


def deep_planner(runtime: AgentRuntime, s: Settings, tools: list):
    """Deep Agent: three models, MCP tools, and skills that are read on demand from a read-only directory."""
    research = [t for t in tools if t.name in ("search_guidelines", "get_guideline")]
    return create_deep_agent(
        model=runtime.model(),
        tools=tools,
        system_prompt=PLANNER,
        skills=["/skills/"],
        backend=CompositeBackend(
            default=StateBackend(),
            routes={"/skills/": FilesystemBackend(root_dir=s.skills_dir / "planner", virtual_mode=True)},
        ),
        permissions=[FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")],
        middleware=runtime.budget(),
        subagents=[
            {
                "name": "evidence-researcher",
                "description": "Finds guidelines relevant to the goal and returns them with their IDs.",
                "system_prompt": RESEARCHER,
                "tools": research,
                "model": runtime.model("evidence-researcher"),
                "middleware": runtime.budget(),
            },
            {
                "name": "plan-critic",
                "description": "Finds gaps and guideline conflicts in a draft plan. Give it the full draft.",
                "system_prompt": CRITIC,
                "tools": [],
                "model": runtime.model("plan-critic"),
                "middleware": runtime.budget(),
            },
        ],
        response_format=ToolStrategy(PlanDraft),
        name="planning-deep-agent",
    )


async def draft_plan(runtime: AgentRuntime, s: Settings, state: PlannerState, config: dict) -> PlanDraft:
    request = {k: state.get(k) for k in ("task_id", "goal", "context", "feedback")}
    async with runtime.tools() as tools:
        agent = deep_planner(runtime, s, tools)
        message = HumanMessage(f"Plan this goal.\n{data_block(request)}")
        result = await agent.ainvoke({"messages": [message]}, config | {"recursion_limit": 100})
    if result.get("structured_response") is None:
        raise RuntimeError("deep agent finished without a structured plan")
    return PlanDraft.model_validate(result["structured_response"])


# ---- reviewers ---------------------------------------------------------------------------------------


class ReviewerState(TypedDict, total=False):
    plan: dict
    attempts: int
    evidence: list[str]
    error: str | None
    draft: ReviewDraft | None


def evidence_ids(messages: list) -> list[str]:
    """IDs that tools really returned in this run."""
    found: set[str] = set()
    for message in messages:
        if isinstance(message, ToolMessage) and message.status == "success":
            text = message.content if isinstance(message.content, str) else json.dumps(message.content)
            found.update(_EVIDENCE_ID.findall(text.replace('\\"', '"')))
    return sorted(found)


def reviewer_graph(runtime: AgentRuntime, s: Settings, tools: list):
    """investigate -> validate, one retry, then an explicit abstention."""
    skills = "\n\n".join(skill.body for skill in load_skills(s.skills_dir / s.agent_role))
    agent = create_agent(
        model=runtime.model(),
        tools=tools,
        system_prompt=f"{REVIEWER[s.agent_role]}\n\n{skills}",
        middleware=runtime.budget(),
        response_format=ToolStrategy(ReviewDraft, handle_errors=False),
        name=f"{s.agent_role}-investigator",
    )

    async def investigate(state: ReviewerState, config) -> ReviewerState:
        content = f"Review this plan.\n{data_block(state['plan'])}"
        if state.get("error"):
            content += f"\nYour previous review was unusable: {state['error']}. Start again."
        attempts = state.get("attempts", 0) + 1
        try:
            result = await agent.ainvoke({"messages": [HumanMessage(content)]}, config)
        except (StructuredOutputError, ModelCallLimitExceededError, ToolCallLimitExceededError) as e:
            return {"draft": None, "error": f"{type(e).__name__}", "attempts": attempts}
        return {
            "draft": result.get("structured_response"),
            "evidence": evidence_ids(result["messages"]),
            "attempts": attempts,
            "error": None,
        }

    def validate(state: ReviewerState) -> ReviewerState:
        draft = state.get("draft")
        if draft is None:
            return {"error": state.get("error") or "no structured review"}
        invented = sorted(set(draft.evidence_refs) - set(state["evidence"]))
        if invented:
            return {"error": f"evidence_refs were not returned by any tool: {invented}"}
        if draft.decision == "approve" and not draft.evidence_refs:
            return {"error": "an approval must cite the guidelines it relied on"}
        return {"error": None}

    def route(state: ReviewerState) -> str:
        if state["error"] is None:
            return END
        return "investigate" if state["attempts"] < MAX_ATTEMPTS else "abstain"

    def abstain(state: ReviewerState) -> ReviewerState:
        return {
            "draft": ReviewDraft(decision="abstain", confidence=0, summary=f"No valid review: {state['error']}"[:500])
        }

    graph = StateGraph(ReviewerState)
    graph.add_node("investigate", investigate)
    graph.add_node("validate", validate)
    graph.add_node("abstain", abstain)
    graph.add_edge(START, "investigate")
    graph.add_edge("investigate", "validate")
    graph.add_conditional_edges("validate", route, ["investigate", "abstain", END])
    graph.add_edge("abstain", END)
    return graph.compile(name=f"{s.agent_role}-reviewer")


async def review_plan(runtime: AgentRuntime, s: Settings, plan: dict, config: dict) -> ReviewDraft:
    async with runtime.tools() as tools:
        result = await reviewer_graph(runtime, s, tools).ainvoke({"plan": plan}, config | {"recursion_limit": 60})
    return result["draft"]
