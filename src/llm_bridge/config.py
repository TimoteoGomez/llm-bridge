"""Typed application settings loaded from environment variables or a local .env file."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for LLM Bridge.

    The CCAD API key is required. Keep it in the process environment or in an
    untracked local ``.env`` file; never pass it through MCP tool arguments.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    ccad_api_key: SecretStr
    ccad_base_url: str = "https://chat.ccad.unc.edu.ar/api"
    ccad_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    llm_bridge_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("ccad_base_url")
    @classmethod
    def validate_ccad_base_url(cls, value: str) -> str:
        """Accept only absolute HTTP(S) URLs and normalize the trailing slash."""
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("CCAD_BASE_URL must be an absolute HTTP(S) URL")
        return value.rstrip("/")


def load_settings() -> Settings:
    """Load and validate runtime settings."""
    return Settings()
