import asyncio
import os

import httpx
import pytest
from conftest import GOVERNANCE, TOKENS
from fastmcp import Client
from fastmcp.exceptions import ToolError

from contract_agents.governance import Policy, PolicyDenied, PolicyUnavailable
from contract_agents.mcp_server.knowledge import Guidelines
from contract_agents.mcp_server.server import McpSettings, create_server


def call(url: str, token: str | None, work):
    async def run():
        async with Client(url, auth=token) as client:
            return await work(client)

    return asyncio.run(run())


def names(url, role):
    return {t.name for t in call(url, TOKENS[role], lambda c: c.list_tools())}


def test_each_agent_sees_only_its_tools(mcp_url):
    assert names(mcp_url, "risk") == names(mcp_url, "policy") == {"search_guidelines", "get_guideline"}
    assert "get_review_history" in names(mcp_url, "planner")


def test_hidden_tools_cannot_be_called_either(mcp_url):
    with pytest.raises(ToolError, match="risk may not tool.call get_review_history"):
        call(mcp_url, TOKENS["risk"], lambda c: c.call_tool("get_review_history", {"task_id": "T1"}))


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong-token-0123456789"}])
def test_unauthenticated_callers_are_rejected(mcp_url, headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    accept = {"Accept": "application/json, text/event-stream"}
    assert httpx.post(mcp_url, json=body, headers=headers | accept).status_code == 401


def test_tool_input_is_validated(mcp_url):
    for bad in ("../../etc/passwd", "SEC-1", ""):
        with pytest.raises(ToolError):
            call(mcp_url, TOKENS["risk"], lambda c, bad=bad: c.call_tool("get_guideline", {"guideline_id": bad}))


def test_server_refuses_to_start_without_authentication():
    with pytest.raises(ValueError, match="never runs without authentication"):
        create_server(McpSettings(_env_file=None))


@pytest.mark.parametrize(
    "query,expected",
    [
        ("database migration backups", "OPS-04"),
        ("new vendors contract", "VND-04"),
        ("restricted data region", "SEC-01"),
    ],
)
def test_search_ranks_the_right_guideline_first(query, expected):
    guidelines = Guidelines(McpSettings(_env_file=None).knowledge_file)
    assert guidelines.search(query, 3)[0]["id"] == expected
    assert guidelines.search("zzz qqq", 3) == []


def test_policy_engine_and_local_rules_agree(opa_url):
    remote, local = Policy(GOVERNANCE / "data.json", opa_url), Policy(GOVERNANCE / "data.json", None)
    for agent in ("planner", "risk", "policy", "ghost"):
        for action, resource in (
            ("tool.call", "get_review_history"), ("event.publish", "task.review"), ("event.publish", "task.outcome"),
            ("model.use", "planning"), ("delete", "x"),
        ):  # fmt: skip
            assert remote.allows(agent, action, resource)[0] == local.allows(agent, action, resource)[0]
    with pytest.raises(PolicyDenied):
        remote.require("planner", "event.publish", "task.review")


def test_nothing_is_allowed_when_the_policy_engine_is_down():
    with pytest.raises(PolicyUnavailable):
        Policy(GOVERNANCE / "data.json", "http://127.0.0.1:9").require("planner", "event.publish", "task.plan")


@pytest.mark.skipif(not os.environ.get("TEST_REVIEW_DB_URL"), reason="needs a coordinator database")
def test_review_history_is_readable(mcp_url):
    result = call(mcp_url, TOKENS["planner"], lambda c: c.call_tool("get_review_history", {"task_id": "nobody"}))
    assert result.data == []
