"""CCAD provider integration."""

from __future__ import annotations

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionMessageParam

from llm_bridge.config import Settings


class CCADProvider:
    """Client adapter for the CCAD OpenAI-compatible API."""

    def __init__(self, settings: Settings) -> None:
        self._client = AsyncOpenAI(
            base_url=settings.ccad_base_url,
            api_key=settings.ccad_api_key.get_secret_value(),
            timeout=settings.ccad_timeout_seconds,
        )

    async def list_models(self) -> list[str]:
        """Return model identifiers available from CCAD."""
        response = await self._client.models.list()
        return [model.id for model in response.data]

    async def create_chat_completion(
        self,
        *,
        model: str,
        messages: list[ChatCompletionMessageParam],
    ) -> ChatCompletion:
        """Create a chat completion using a CCAD model."""
        return await self._client.chat.completions.create(
            model=model,
            messages=messages,
        )

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.close()
