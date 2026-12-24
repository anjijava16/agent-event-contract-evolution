"""An OpenAI-compatible endpoint with canned behaviour, used only by the tests.

It lets the LIVE path run for real, including tool calls, sub-agents and structured output, without a model.
It holds no state: each reply depends only on the conversation it is sent, as with a real model.
"""

import json
import re
import uuid

from fastapi import FastAPI, Request


def _text(message: dict) -> str:
    content = message.get("content") or ""
    return content if isinstance(content, str) else json.dumps(content)


def decide(body: dict) -> tuple[str, dict] | str:
    offered = {t["function"]["name"] for t in body.get("tools", [])}
    messages = body["messages"]
    called = [c["function"]["name"] for m in messages for c in m.get("tool_calls") or []]
    results = " ".join(_text(m) for m in messages if m["role"] == "tool")
    request = " ".join(_text(m) for m in messages if m["role"] == "user")
    ids = re.findall(r'"id"\s*:\s*"([A-Z]{2,4}-\d{2})"', results.replace('\\"', '"'))

    if "ReviewDraft" in offered:
        if "LOOP" in request:
            return "search_guidelines", {"query": "production rollback"}
        if not called:
            return "search_guidelines", {"query": "production change rollback data"}
        if "PROSE" in request:
            return "I approve this plan."
        cited = ["FAKE-99"] if "INVENT" in request else ids[:1]
        deny = "DANGER" in request and "rollback added" not in request
        review = {"decision": "deny" if deny else "approve", "confidence": 0.9, "evidence_refs": cited}
        return "ReviewDraft", review | {
            "summary": "no rollback for the DANGER step" if deny else "controls are in place"
        }
    if "PlanDraft" in offered:
        if '"feedback": [{' in request and "get_review_history" not in called:
            return "get_review_history", {"task_id": re.search(r'"task_id": "([^"]+)"', request)[1]}
        if called.count("task") == 0:
            return "task", {"description": "Find guidelines", "subagent_type": "evidence-researcher"}
        if called.count("task") == 1:
            return "task", {"description": "Criticise the draft", "subagent_type": "plan-critic"}
        steps = ["Deploy the DANGER change" if "DANGER" in request else "Deploy the change", "Monitor"]
        if "no rollback" in results:
            steps.append("rollback added after review")
        return "PlanDraft", {"steps": steps, "rationale": "Follows OPS-03"}
    if "search_guidelines" in offered and not called:
        return "search_guidelines", {"query": "production change rollback"}
    return f"Findings: {', '.join(ids) or 'none'}"


def create_stub() -> FastAPI:
    app = FastAPI()
    app.state.models = []

    @app.post("/v1/chat/completions")
    async def complete(request: Request) -> dict:
        body = await request.json()
        app.state.models.append(body["model"])
        answer = decide(body)
        message: dict = {"role": "assistant", "content": answer if isinstance(answer, str) else None}
        if not isinstance(answer, str):
            call = {"name": answer[0], "arguments": json.dumps(answer[1])}
            message["tool_calls"] = [{"id": f"call_{uuid.uuid4().hex[:12]}", "type": "function", "function": call}]
        finish = "tool_calls" if message.get("tool_calls") else "stop"
        return {
            "id": "stub", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
        }  # fmt: skip

    return app
