import socket
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Role = Literal["planner", "risk", "policy"]
Provider = Literal["claude", "azure-openai", "gpt-oss"]
PROJECT = Path(__file__).parents[2]


class Settings(BaseSettings):
    """All configuration comes from the environment. Secrets are never logged."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    agent_role: Role
    agent_api_key: SecretStr = Field(min_length=16)
    # LIVE calls models and records the structured result; RECORDED replays those results;
    # SCRIPTED uses fixed rules and needs no credentials.
    decision_mode: Literal["LIVE", "RECORDED", "SCRIPTED"] = "SCRIPTED"
    recordings_dir: Path = Path("recordings")
    contracts_dir: Path = PROJECT.parent / "contracts"
    config_dir: Path = PROJECT / "config"
    skills_dir: Path = PROJECT / "skills"
    governance_file: Path = PROJECT.parent / "governance" / "data.json"

    opa_url: str | None = None
    mcp_url: str | None = None
    mcp_token: SecretStr | None = None

    # Contract version this agent writes. Changing it on one agent creates a mixed-version deployment.
    review_schema_version: Literal[1, 2, 3] = 1

    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_security_protocol: str = "PLAINTEXT"
    kafka_sasl_mechanism: str | None = None
    kafka_sasl_username: str | None = None
    kafka_sasl_password: SecretStr | None = None
    schema_registry_url: str = "http://localhost:8081"
    # Becomes part of transactional.id, so it must differ between replicas of the same role.
    instance_id: str = Field(default_factory=socket.gethostname)
    max_handler_attempts: int = 4
    # A worker that cannot go on ends the process, so that Docker or Kubernetes starts a new one.
    exit_on_worker_failure: bool = True

    checkpoint_db_url: SecretStr | None = None

    # With a gateway, provider keys live only in LiteLLM and the *_model names are used as labels in events.
    model_gateway_url: str | None = None
    model_gateway_key: SecretStr | None = None
    model_timeout_seconds: float = 90
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-6"
    azure_openai_api_key: SecretStr | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str | None = None
    gpt_oss_base_url: str | None = None
    gpt_oss_api_key: SecretStr | None = None
    gpt_oss_model: str = "openai/gpt-oss-120b"

    phoenix_collector_endpoint: str | None = None
    phoenix_api_key: SecretStr | None = None
    phoenix_project_name: str = "agent-event-contract-evolution"

    @model_validator(mode="after")
    def check(self) -> "Settings":
        if self.decision_mode == "LIVE":
            needed = {"MCP_URL": self.mcp_url, "MCP_TOKEN": self.mcp_token, "OPA_URL": self.opa_url}
            missing = [name for name, value in needed.items() if not value]
            if missing:
                raise ValueError(f"LIVE mode needs {', '.join(missing)}")
        return self
