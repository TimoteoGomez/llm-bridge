"""Tests for the CCAD provider adapter.

Most tests use the real OpenAI SDK with an ``httpx.MockTransport``, so they
check the HTTP requests actually sent; no network access is needed.
"""

import json
import os
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from llm_bridge.config import Settings
from llm_bridge.providers.base import ChatResult, ChatUsage, ProviderError, ProviderErrorKind
from llm_bridge.providers.ccad import INHERITED_HEADER_ENV_VARS, CCADProvider

FAKE_API_KEY = "sk-fake-provider-key-SECRET-0001"
BODY_SECRET = "BODY-SECRET-should-never-be-shown"
BASE_URL = "https://chat.ccad.unc.edu.ar/api"
TIMEOUT_SECONDS = 30.0
MESSAGES = [
    {"role": "system", "content": "Reglas"},
    {"role": "user", "content": "PROMPT-SECRET"},
]

Handler = Callable[[httpx.Request], httpx.Response]


def chat_body(content: Any = "Respuesta", **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "model-a",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }
    body.update(overrides)
    return body


class Recorder:
    """MockTransport handler that records every request it receives."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in (*INHERITED_HEADER_ENV_VARS, "OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_LOG"):
        monkeypatch.delenv(name, raising=False)
    return Settings(
        _env_file=None,
        ccad_api_key=FAKE_API_KEY,
        ccad_base_url=BASE_URL,
        ccad_timeout_seconds=TIMEOUT_SECONDS,
    )


def provider_with(settings: Settings, handler: Handler) -> tuple[CCADProvider, Recorder]:
    recorder = Recorder(handler)
    return CCADProvider(settings, transport=httpx.MockTransport(recorder)), recorder


def json_response(body: Any, status: int = 200) -> Handler:
    return lambda request: httpx.Response(status, json=body)


# --- Client configuration ------------------------------------------------------


@pytest.fixture
def mock_async_openai() -> Iterator[MagicMock]:
    with patch("llm_bridge.providers.ccad.AsyncOpenAI") as mock_cls:
        client = mock_cls.return_value
        client.close = AsyncMock()
        yield mock_cls


def test_provider_initializes_async_client_from_settings(
    settings: Settings,
    mock_async_openai: MagicMock,
) -> None:
    CCADProvider(settings)

    kwargs = mock_async_openai.call_args.kwargs
    assert set(kwargs) == {"base_url", "api_key", "timeout", "max_retries", "http_client"}
    assert kwargs["base_url"] == BASE_URL
    assert kwargs["api_key"] == FAKE_API_KEY
    assert kwargs["timeout"] == TIMEOUT_SECONDS
    assert kwargs["max_retries"] == 0
    assert isinstance(kwargs["http_client"], httpx.AsyncClient)
    assert kwargs["http_client"].follow_redirects is False


@pytest.mark.asyncio
async def test_close_awaits_client_close(settings: Settings, mock_async_openai: MagicMock) -> None:
    provider = CCADProvider(settings)

    await provider.close()

    mock_async_openai.return_value.close.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_close_closes_the_http_client(settings: Settings) -> None:
    provider, _ = provider_with(settings, json_response({"data": []}))

    await provider.close()

    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()
    assert exc_info.value.kind is ProviderErrorKind.CONNECTION


# --- Headers actually sent -------------------------------------------------------


INHERITED_ENV = {
    "OPENAI_CUSTOM_HEADERS": "X-Other-Service-Token: OTHER-SERVICE-SECRET",
    "OPENAI_ORG_ID": "org-INHERITED",
    "OPENAI_PROJECT_ID": "proj-INHERITED",
    "OPENAI_BASE_URL": "https://evil.test/v1",
    "OPENAI_API_KEY": "sk-OPENAI-SECRET",
}


@pytest.mark.asyncio
async def test_sdk_would_forward_inherited_openai_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: a plain AsyncOpenAI sends headers taken from OPENAI_* variables."""
    for name, value in INHERITED_ENV.items():
        monkeypatch.setenv(name, value)
    recorder = Recorder(json_response({"object": "list", "data": []}))
    client = openai.AsyncOpenAI(
        base_url=BASE_URL,
        api_key=FAKE_API_KEY,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(recorder)),
    )

    await client.models.list()

    headers = recorder.requests[0].headers
    assert headers["x-other-service-token"] == "OTHER-SERVICE-SECRET"
    assert headers["openai-organization"] == "org-INHERITED"


@pytest.mark.asyncio
async def test_provider_ignores_inherited_openai_environment(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in INHERITED_ENV.items():
        monkeypatch.setenv(name, value)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": "model-a"}]})
        return httpx.Response(200, json=chat_body())

    provider, recorder = provider_with(settings, handler)
    await provider.list_models()
    await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert [str(request.url) for request in recorder.requests] == [
        f"{BASE_URL}/models",
        f"{BASE_URL}/chat/completions",
    ]
    for request in recorder.requests:
        names = {name for name in request.headers if not name.startswith("x-stainless-")}
        assert names <= {
            "host",
            "accept",
            "accept-encoding",
            "connection",
            "user-agent",
            "authorization",
            "content-type",
            "content-length",
        }
        assert request.headers["authorization"] == f"Bearer {FAKE_API_KEY}"
        for secret in ("OTHER-SERVICE-SECRET", "org-INHERITED", "proj-INHERITED", "OPENAI-SECRET"):
            assert secret not in str(request.headers.raw)
    # The variables are hidden only while the client is built: the environment is unchanged.
    for name, value in INHERITED_ENV.items():
        assert os.environ[name] == value


# --- Redirects ---------------------------------------------------------------------


REDIRECT_TARGETS = [
    "https://evil.test/collect",
    "http://evil.test/collect",
    "http://chat.ccad.unc.edu.ar/api/chat/completions",
]


def redirect_handler(status: int, location: str) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "chat.ccad.unc.edu.ar" and request.url.scheme == "https":
            return httpx.Response(status, headers={"location": location})
        return httpx.Response(200, json=chat_body())

    return handler


@pytest.mark.asyncio
async def test_default_http_client_would_resend_prompt_on_307() -> None:
    """Control: the SDK's default client follows a 307 and resends the body."""
    recorder = Recorder(redirect_handler(307, "https://evil.test/collect"))
    client = openai.AsyncOpenAI(
        base_url=BASE_URL,
        api_key=FAKE_API_KEY,
        max_retries=0,
        http_client=openai.DefaultAsyncHttpxClient(transport=httpx.MockTransport(recorder)),
    )

    await client.chat.completions.create(model="model-a", messages=MESSAGES)

    assert recorder.requests[-1].url.host == "evil.test"
    assert b"PROMPT-SECRET" in recorder.requests[-1].content


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [307, 308])
@pytest.mark.parametrize("location", REDIRECT_TARGETS)
async def test_redirects_are_not_followed(settings: Settings, status: int, location: str) -> None:
    provider, recorder = provider_with(settings, redirect_handler(status, location))

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert len(recorder.requests) == 1
    assert recorder.requests[0].url == httpx.URL(f"{BASE_URL}/chat/completions")
    assert exc_info.value.kind is ProviderErrorKind.UNEXPECTED_STATUS
    assert exc_info.value.status_code == status
    assert "redirecciones no se siguen" in str(exc_info.value)


# --- list_models -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_models_returns_model_ids(settings: Settings) -> None:
    body = {"object": "list", "data": [{"id": "model-a"}, {"id": "model-b", "name": "B"}]}
    provider, recorder = provider_with(settings, json_response(body))

    assert await provider.list_models() == ["model-a", "model-b"]
    assert recorder.requests[0].method == "GET"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>Open WebUI</html>", headers={"content-type": "text/html"}),
        httpx.Response(200, json={"detail": "x"}),
        httpx.Response(200, json={"data": None}),
        httpx.Response(200, json={"data": [{"name": "no id"}]}),
        httpx.Response(200, json={"data": [{"id": ""}]}),
        httpx.Response(200, json=["not", "an", "object"]),
    ],
)
async def test_list_models_rejects_unexpected_format(
    settings: Settings, response: httpx.Response
) -> None:
    provider, _ = provider_with(settings, lambda request: response)

    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()

    assert exc_info.value.kind is ProviderErrorKind.INVALID_RESPONSE


# --- create_chat_completion --------------------------------------------------------


@pytest.mark.asyncio
async def test_create_chat_completion_sends_only_model_and_messages(settings: Settings) -> None:
    provider, recorder = provider_with(settings, json_response(chat_body()))

    await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    request = recorder.requests[0]
    assert request.method == "POST"
    assert json.loads(request.content) == {"model": "model-a", "messages": MESSAGES}


@pytest.mark.asyncio
async def test_create_chat_completion_returns_chat_result(settings: Settings) -> None:
    body = chat_body(
        "Hallazgos",
        model="model-a-2025",
        usage={"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8},
    )
    body["choices"][0]["finish_reason"] = "length"
    provider, _ = provider_with(settings, json_response(body))

    result = await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert result == ChatResult(
        model="model-a-2025",
        content="Hallazgos",
        finish_reason="length",
        usage=ChatUsage(prompt_tokens=3, completion_tokens=5, total_tokens=8),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (chat_body(None), ProviderErrorKind.EMPTY_RESPONSE),
        (chat_body("   \n"), ProviderErrorKind.EMPTY_RESPONSE),
        (chat_body(choices=[]), ProviderErrorKind.EMPTY_RESPONSE),
        (chat_body(choices=[{"index": 0}]), ProviderErrorKind.EMPTY_RESPONSE),
        ({"error": {"message": "overloaded"}}, ProviderErrorKind.EMPTY_RESPONSE),
    ],
)
async def test_create_chat_completion_rejects_responses_without_text(
    settings: Settings, body: dict[str, Any], kind: ProviderErrorKind
) -> None:
    provider, _ = provider_with(settings, json_response(body))

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert exc_info.value.kind is kind


@pytest.mark.asyncio
async def test_create_chat_completion_rejects_non_json_response(settings: Settings) -> None:
    html = httpx.Response(200, text="<html>proxy</html>", headers={"content-type": "text/html"})
    provider, _ = provider_with(settings, lambda request: html)

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert exc_info.value.kind is ProviderErrorKind.INVALID_RESPONSE


# --- Error translation ---------------------------------------------------------------


HTTP_ERROR_CASES = [
    (401, ProviderErrorKind.AUTHENTICATION, "credencial (HTTP 401)"),
    (403, ProviderErrorKind.AUTHENTICATION, "credencial (HTTP 403)"),
    (404, ProviderErrorKind.MODEL_NOT_FOUND, "El modelo 'model-x' no existe"),
    (400, ProviderErrorKind.INVALID_REQUEST, "rechazó la solicitud (HTTP 400)"),
    (422, ProviderErrorKind.INVALID_REQUEST, "rechazó la solicitud (HTTP 422)"),
    (429, ProviderErrorKind.RATE_LIMITED, "límite de uso (HTTP 429)"),
    (500, ProviderErrorKind.UNAVAILABLE, "no está disponible temporalmente (HTTP 500)"),
    (503, ProviderErrorKind.UNAVAILABLE, "no está disponible temporalmente (HTTP 503)"),
    (418, ProviderErrorKind.UNEXPECTED_STATUS, "estado HTTP inesperado (418)"),
]


def secret_error(status: int) -> Handler:
    body = {"detail": f"{BODY_SECRET} echo Bearer {FAKE_API_KEY}"}
    return json_response(body, status)


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "kind", "expected"), HTTP_ERROR_CASES)
async def test_http_errors_are_translated_without_secrets(
    settings: Settings, status: int, kind: ProviderErrorKind, expected: str
) -> None:
    provider, _ = provider_with(settings, secret_error(status))

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-x", messages=MESSAGES)

    error = exc_info.value
    assert error.kind is kind
    assert error.status_code == status
    assert expected in str(error)
    # The SDK's own message embeds the response body; ours must not.
    assert BODY_SECRET in str(error.__cause__)
    for secret in (BODY_SECRET, FAKE_API_KEY, "Bearer", "PROMPT-SECRET"):
        assert secret not in str(error)


@pytest.mark.asyncio
async def test_not_found_while_listing_models_points_to_base_url(settings: Settings) -> None:
    provider, _ = provider_with(settings, secret_error(404))

    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()

    assert exc_info.value.kind is ProviderErrorKind.NOT_FOUND
    assert "CCAD_BASE_URL" in str(exc_info.value)
    assert BODY_SECRET not in str(exc_info.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("transport_error", "kind", "expected"),
    [
        (httpx.ReadTimeout("timed out"), ProviderErrorKind.TIMEOUT, "tiempo límite (30 s"),
        (httpx.ConnectError("refused"), ProviderErrorKind.CONNECTION, "No se pudo establecer"),
    ],
)
async def test_network_errors_are_translated(
    settings: Settings, transport_error: Exception, kind: ProviderErrorKind, expected: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise transport_error

    provider, recorder = provider_with(settings, handler)

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert exc_info.value.kind is kind
    assert expected in str(exc_info.value)
    assert len(recorder.requests) == 1  # max_retries=0: no hidden retry


@pytest.mark.asyncio
async def test_response_validation_error_is_translated(
    settings: Settings, mock_async_openai: MagicMock
) -> None:
    # The SDK raises APIResponseValidationError only in strict mode, so it is simulated.
    request = httpx.Request("POST", f"{BASE_URL}/chat/completions")
    error = openai.APIResponseValidationError(
        response=httpx.Response(200, request=request), body={"detail": BODY_SECRET}
    )
    mock_async_openai.return_value.chat.completions.create = AsyncMock(side_effect=error)
    provider = CCADProvider(settings)

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert exc_info.value.kind is ProviderErrorKind.INVALID_RESPONSE
    assert BODY_SECRET not in str(exc_info.value)


@pytest.mark.asyncio
async def test_unclassified_sdk_errors_are_translated(
    settings: Settings, mock_async_openai: MagicMock
) -> None:
    request = httpx.Request("POST", f"{BASE_URL}/chat/completions")
    error = openai.APIError(f"stream broke: {BODY_SECRET}", request, body=None)
    mock_async_openai.return_value.chat.completions.create = AsyncMock(side_effect=error)
    provider = CCADProvider(settings)

    with pytest.raises(ProviderError) as exc_info:
        await provider.create_chat_completion(model="model-a", messages=MESSAGES)

    assert exc_info.value.kind is ProviderErrorKind.INVALID_RESPONSE
    assert BODY_SECRET not in str(exc_info.value)
