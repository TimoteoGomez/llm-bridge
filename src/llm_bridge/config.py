"""Typed application settings loaded from environment variables or a local .env file."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The only host the CCAD API key may be sent to.
CCAD_ALLOWED_HOSTNAME = "chat.ccad.unc.edu.ar"
#: Ports accepted in ``CCAD_BASE_URL`` (``None`` means "not specified", i.e. 443).
_ALLOWED_PORTS = {None, 443}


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
        # Never include rejected values (which may be credentials) in error messages.
        hide_input_in_errors=True,
    )

    ccad_api_key: SecretStr
    ccad_base_url: str = "https://chat.ccad.unc.edu.ar/api"
    ccad_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    llm_bridge_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("ccad_api_key")
    @classmethod
    def validate_ccad_api_key(cls, value: SecretStr) -> SecretStr:
        """Reject keys that cannot be a bearer token, without echoing them.

        An empty value (as left by copying ``.env.example``), whitespace,
        control or non-ASCII characters are configuration mistakes: fail at
        startup instead of on the first request.
        """
        secret = value.get_secret_value()
        if not secret or not all("!" <= char <= "~" for char in secret):
            raise ValueError(
                "CCAD_API_KEY must be non-empty printable ASCII without whitespace "
                "or control characters"
            )
        return value

    @field_validator("ccad_base_url")
    @classmethod
    def validate_ccad_base_url(cls, value: str) -> str:
        """Restrict the provider URL to the official CCAD host over HTTPS.

        The API key is sent as a bearer token to this URL, so a misconfigured
        value must never redirect it to another destination. Error messages do
        not echo the value, which could itself contain credentials.
        """
        if any(char.isspace() or not char.isprintable() or char == "\\" for char in value):
            raise ValueError("CCAD_BASE_URL contains whitespace, control or backslash characters")
        if "?" in value or "#" in value:
            raise ValueError("CCAD_BASE_URL must not contain a query string or fragment")

        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("CCAD_BASE_URL must be an absolute HTTPS URL")
        if "@" in parsed.netloc:
            raise ValueError("CCAD_BASE_URL must not embed credentials")
        if parsed.hostname != CCAD_ALLOWED_HOSTNAME:
            raise ValueError(f"CCAD_BASE_URL host must be {CCAD_ALLOWED_HOSTNAME}")
        try:
            port = parsed.port
        except ValueError:
            raise ValueError("CCAD_BASE_URL has an invalid port") from None
        if port not in _ALLOWED_PORTS:
            raise ValueError("CCAD_BASE_URL must use the standard HTTPS port")

        return value.rstrip("/")


def load_settings() -> Settings:
    """Load and validate runtime settings."""
    return Settings()


def format_settings_error(error: ValidationError) -> str:
    """Describe a settings validation failure without echoing any input value.

    Pydantic's default message includes the rejected input, which could be a
    credential; this summary only lists the variable name and the reason.
    """
    lines = []
    for item in error.errors(include_input=False, include_url=False):
        field = ".".join(str(part) for part in item["loc"]).upper() or "SETTINGS"
        lines.append(f"- {field}: {item['msg']}")
    return "\n".join(lines)
