"""MCP server settings.

Purpose:
    Which folders the tools may read (roots), limits on output size, and switches for tools that execute code.
Must not contain:
    Secret defaults. A GitHub token, if any, is read from the environment by the GitHub adapter only.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGISOPS_MCP_", env_file=".env", extra="ignore")

    # folders the tools may read; a repository argument must be inside one of them
    roots: list[Path] = Field(default_factory=lambda: [Path.cwd()])
    max_files: int = Field(default=20_000, ge=1)
    max_file_bytes: int = Field(default=1_000_000, ge=1)
    max_results: int = Field(default=200, ge=1, le=5000)
    command_timeout_s: float = Field(default=60, ge=1, le=900)
    allow_test_run: bool = False  # running a repository's tests executes its code: off unless switched on
    github_api: str = "https://api.github.com"
    # observability and the simulated environment (Phase 8)
    prometheus_url: str = "http://127.0.0.1:9091"
    loki_url: str = "http://127.0.0.1:3102"
    tempo_url: str = "http://127.0.0.1:3201"
    controller_url: str = "http://127.0.0.1:8210"  # deployment controller of the simulated company
    memory_limit_bytes: int = 512 * 1024 * 1024  # container memory limit the memory ratio is computed against


@lru_cache
def get_settings() -> McpSettings:
    return McpSettings()
