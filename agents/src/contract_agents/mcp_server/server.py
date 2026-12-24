"""FastMCP server over streamable HTTP. Every tool is read-only."""

import logging
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.jwt import JWTVerifier
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..governance import Policy
from .auth import AgentTokens, ToolAuthorization
from .knowledge import Guidelines
from .reviews import ReviewHistory

PROJECT = Path(__file__).parents[3]


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # One token per agent as JSON, for example {"planner": "...", "risk": "...", "policy": "..."}
    mcp_tokens: dict[str, SecretStr] = {}
    # Alternative for shared environments: verify JWTs whose client_id or subject is the agent name.
    mcp_jwks_uri: str | None = None
    mcp_jwt_issuer: str | None = None
    mcp_jwt_audience: str | None = None
    opa_url: str | None = None
    governance_file: Path = PROJECT.parent / "governance" / "data.json"
    knowledge_file: Path = PROJECT / "knowledge" / "guidelines.json"
    review_db_url: SecretStr | None = None
    mcp_port: int = 8000


def create_server(s: McpSettings) -> FastMCP:
    if s.mcp_jwks_uri:
        if not (s.mcp_jwt_issuer and s.mcp_jwt_audience):
            raise ValueError("MCP_JWT_ISSUER and MCP_JWT_AUDIENCE are required with MCP_JWKS_URI")
        auth = JWTVerifier(jwks_uri=s.mcp_jwks_uri, issuer=s.mcp_jwt_issuer, audience=s.mcp_jwt_audience)
    elif s.mcp_tokens:
        auth = AgentTokens({agent: token.get_secret_value() for agent, token in s.mcp_tokens.items()})
    else:
        raise ValueError("set MCP_TOKENS or MCP_JWKS_URI: this server never runs without authentication")
    guidelines = Guidelines(s.knowledge_file)
    history = ReviewHistory(s.review_db_url.get_secret_value()) if s.review_db_url else None
    server = FastMCP(
        "contract-agent-tools",
        instructions="Read-only tools for planning and reviewing.",
        auth=auth,
        middleware=[ToolAuthorization(Policy(s.governance_file, s.opa_url))],
        mask_error_details=True,
    )

    @server.tool
    def search_guidelines(
        query: Annotated[str, Field(min_length=2, max_length=300, description="For example: data migration backup")],
        limit: Annotated[int, Field(ge=1, le=8)] = 4,
    ) -> list[dict]:
        """Find the organisation's guidelines that match some keywords, best match first."""
        return guidelines.search(query, limit)

    @server.tool
    def get_guideline(guideline_id: Annotated[str, Field(pattern=r"^[A-Z]{2,4}-\d{2}$")]) -> dict:
        """Read one guideline by its ID."""
        found = guidelines.get(guideline_id)
        if found is None:
            raise ToolError(f"no guideline {guideline_id}")
        return found

    @server.tool
    def get_review_history(task_id: Annotated[str, Field(min_length=1, max_length=100)]) -> list[dict]:
        """Earlier reviews of a task's plans, newest first, with the reviewers' reasons."""
        if history is None:
            raise ToolError("review history is not configured")
        return history.for_task(task_id)

    @server.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @server.custom_route("/metrics", methods=["GET"])
    async def metrics(_: Request) -> Response:
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = McpSettings()
    # Hosts are fixed by the container network, so the browser-oriented origin check is not needed here.
    create_server(s).run(
        transport="http", host="0.0.0.0", port=s.mcp_port, stateless_http=True, host_origin_protection=False
    )


if __name__ == "__main__":
    main()
