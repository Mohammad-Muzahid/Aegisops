"""Application settings.

Purpose:
    One typed place for every setting. Values come from environment variables (prefix AEGISOPS_) or `.env`.
Responsibilities:
    Defaults that are safe for a laptop; validation of values at start-up.
Who calls it:
    Every layer, through `get_settings()`.
Must not contain:
    Secret values as defaults. Keys are read from the environment only.
How to modify:
    Add a field with a type and a safe default, document it in `.env.example`.
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGISOPS_", env_file=".env", extra="ignore")

    environment: Environment = Environment.DEVELOPMENT
    api_host: str = "127.0.0.1"  # local only by default; a deployment sets 0.0.0.0 behind a proxy
    api_port: int = Field(default=8100, ge=1, le=65535)
    log_level: str = "INFO"
    log_json: bool = False

    database_url: SecretStr | None = None  # postgresql+asyncpg://... (Phase 4)
    redis_url: str | None = None  # redis://localhost:6391/0 (Phase 4)

    # AI models (Phase 5). Cheap model for simple steps, strong model for root-cause and code reasoning.
    llm_default: str = "ollama:qwen3:14b"
    llm_reasoning: str = "anthropic:claude-opus-5-5"
    ollama_url: str = "http://127.0.0.1:11434"

    # guardrails (Phase 5): limits every investigation respects
    max_iterations: int = Field(default=12, ge=1, le=100)
    max_tool_calls: int = Field(default=60, ge=1, le=1000)
    investigation_timeout_s: float = Field(default=600, ge=10)
    confidence_threshold: float = Field(default=0.7, ge=0, le=1)
    max_rounds: int = Field(default=2, ge=1, le=5)  # investigate → validate rounds
    validation_settle_s: float = Field(default=30, ge=0, le=600)
    max_concurrent_investigations: int = Field(default=4, ge=1, le=32)
    # with Redis: run investigations in this process (simple) or only in `aegisops-worker` processes (scales)
    run_worker_in_api: bool = True

    # security (Phase 12)
    auth_secret: SecretStr | None = None  # signs access tokens; required in production (openssl rand -hex 32)
    token_ttl_minutes: int = Field(default=480, ge=5, le=7 * 24 * 60)
    allow_dev_identity: bool = True  # X-AegisOps-User/Roles headers; always refused in production
    rate_limit_per_minute: int = Field(default=300, ge=10)
    login_rate_limit_per_minute: int = Field(default=10, ge=1)
    approval_ttl_minutes: int = Field(default=60, ge=5, le=7 * 24 * 60)

    # knowledge and code under investigation (Phase 9)
    runbooks_dir: str = "docs/runbooks"
    embedder: str = "ollama:nomic-embed-text"  # or "hash" (offline, tests)
    app_repo: str | None = "data/sim-repo"  # repository the software and security agents analyse

    def model_post_init(self, _: object) -> None:
        if self.environment is Environment.PRODUCTION and (
            self.auth_secret is None or len(self.auth_secret.get_secret_value()) < 32
        ):
            raise ValueError("AEGISOPS_AUTH_SECRET (32+ characters) is required in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
