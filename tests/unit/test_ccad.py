"""Tests for the CCAD provider adapter."""

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from llm_bridge.config import Settings
from llm_bridge.providers.ccad import CCADProvider

FAKE_API_KEY = "test-token"
BASE_URL = "https://example.test/api"
TIMEOUT_SECONDS = 30.0


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        ccad_api_key=FAKE_API_KEY,
        ccad_base_url=BASE_URL,
        ccad_timeout_seconds=TIMEOUT_SECONDS,
    )


@pytest.fixture
def mock_async_openai() -> Iterator[MagicMock]:
    with patch("llm_bridge.providers.ccad.AsyncOpenAI") as mock_cls:
        client = mock_cls.return_value
        client.models.list = AsyncMock()
        client.chat.completions.create = AsyncMock()
        client.close = AsyncMock()
        yield mock_cls


def test_provider_initializes_async_client_from_settings(
    settings: Settings,
    mock_async_openai: MagicMock,
) -> None:
    CCADProvider(settings)

    mock_async_openai.assert_called_once_with(
        base_url=BASE_URL,
        api_key=FAKE_API_KEY,
        timeout=TIMEOUT_SECONDS,
    )


@pytest.mark.asyncio
async def test_list_models_returns_model_ids(
    settings: Settings,
    mock_async_openai: MagicMock,
) -> None:
    client = mock_async_openai.return_value
    client.models.list.return_value = SimpleNamespace(
        data=[SimpleNamespace(id="model-a"), SimpleNamespace(id="model-b")]
    )
    provider = CCADProvider(settings)

    models = await provider.list_models()

    assert models == ["model-a", "model-b"]
    client.models.list.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_create_chat_completion_forwards_arguments_and_returns_response(
    settings: Settings,
    mock_async_openai: MagicMock,
) -> None:
    client = mock_async_openai.return_value
    expected_response = object()
    client.chat.completions.create.return_value = expected_response
    messages = [{"role": "user", "content": "Hola"}]
    provider = CCADProvider(settings)

    response = await provider.create_chat_completion(model="model-a", messages=messages)

    assert response is expected_response
    client.chat.completions.create.assert_awaited_once_with(
        model="model-a",
        messages=messages,
    )


@pytest.mark.asyncio
async def test_close_awaits_client_close(
    settings: Settings,
    mock_async_openai: MagicMock,
) -> None:
    client = mock_async_openai.return_value
    provider = CCADProvider(settings)

    await provider.close()

    client.close.assert_awaited_once_with()
