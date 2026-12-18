"""Provider-neutral contract shared by provider adapters and the MCP server.

Adapters translate their SDK's responses and exceptions into these types, so
the MCP layer never depends on a specific SDK (such as OpenAI's).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, TypedDict


class ChatMessage(TypedDict):
    """A plain text chat message."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatUsage:
    """Token usage reported by the provider, when available."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ChatResult:
    """Usable text answer of a chat completion."""

    model: str
    content: str
    finish_reason: str | None = None
    usage: ChatUsage | None = None


class ProviderErrorKind(StrEnum):
    """Failure categories the MCP layer can act on."""

    AUTHENTICATION = "authentication"
    MODEL_NOT_FOUND = "model_not_found"
    NOT_FOUND = "not_found"
    INVALID_REQUEST = "invalid_request"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    UNAVAILABLE = "unavailable"
    UNEXPECTED_STATUS = "unexpected_status"
    INVALID_RESPONSE = "invalid_response"
    EMPTY_RESPONSE = "empty_response"


class ProviderError(Exception):
    """An anticipated provider failure.

    ``str(error)`` is safe to show to the calling agent and to log: adapters
    must never put credentials, request headers or response bodies in it.
    """

    def __init__(
        self, kind: ProviderErrorKind, message: str, *, status_code: int | None = None
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code
