"""MCP contract tests: an in-memory ``Client`` talks to the real ``MCPServer``.

Unit tests replace the provider with a mock that follows the provider-neutral
contract. End-to-end tests use the real ``CCADProvider`` and OpenAI SDK with an
``httpx.MockTransport``. No network access or credentials are needed.
"""

import ast
import asyncio
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from mcp import Client

import llm_bridge.server as server_module
from llm_bridge.config import Settings
from llm_bridge.logging_config import configure_logging
from llm_bridge.providers.base import ChatResult, ChatUsage, ProviderError, ProviderErrorKind
from llm_bridge.providers.ccad import CCADProvider
from llm_bridge.server import (
    DELEGATE_SYSTEM_PROMPT,
    MAX_CONTEXT_CHARS,
    MAX_MODEL_ID_CHARS,
    MAX_TASK_CHARS,
    NO_CONTEXT_NOTE,
    build_delegation_messages,
    create_server,
)

FAKE_API_KEY = "sk-fake-server-key-SECRET-0002"
BODY_SECRET = "BODY-SECRET-should-never-be-shown"
CCAD_API = "https://chat.ccad.unc.edu.ar/api"
DELEGATE_DESCRIPTION_SENTENCE = (
    "Delegá una tarea técnica acotada a un modelo de CCAD y recibí su análisis independiente. "
    "El modelo externo no tiene acceso al repositorio ni ejecuta herramientas. "
    "El agente principal debe evaluar la respuesta antes de utilizarla."
)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, ccad_api_key=FAKE_API_KEY, ccad_timeout_seconds=30)


@pytest.fixture
def provider() -> MagicMock:
    mock = MagicMock(spec=CCADProvider)
    mock.list_models = AsyncMock(return_value=["model-a", "model-b"])
    mock.create_chat_completion = AsyncMock(
        return_value=ChatResult(model="model-a", content="Análisis independiente.")
    )
    mock.close = AsyncMock()
    return mock


@pytest.fixture
def provider_factory(provider: MagicMock) -> MagicMock:
    return MagicMock(return_value=provider)


@pytest.fixture
def server(settings: Settings, provider_factory: MagicMock):
    return create_server(settings, provider_factory=provider_factory)


def result_text(result) -> str:
    return "\n".join(block.text for block in result.content)


def contains_exception(error: BaseException | None, target: type[BaseException]) -> bool:
    """Search an exception, its exception groups and its chain for ``target``."""
    if error is None:
        return False
    if isinstance(error, target):
        return True
    if isinstance(error, BaseExceptionGroup):
        return any(contains_exception(inner, target) for inner in error.exceptions)
    return contains_exception(error.__cause__, target) or contains_exception(
        error.__context__, target
    )


# --- Lifespan ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lifespan_creates_provider_once_and_closes_it(
    server, settings: Settings, provider: MagicMock, provider_factory: MagicMock
) -> None:
    provider_factory.assert_not_called()

    async with Client(server) as client:
        provider_factory.assert_called_once_with(settings)
        await client.call_tool("ccad_list_models", {})
        await client.call_tool("ccad_list_models", {})
        provider.close.assert_not_awaited()

    provider_factory.assert_called_once()
    provider.close.assert_awaited_once_with()


class FactoryFailure(Exception):
    pass


@pytest.mark.asyncio
async def test_provider_factory_failure_aborts_startup(settings: Settings) -> None:
    factory = MagicMock(side_effect=FactoryFailure("cannot build provider"))
    server = create_server(settings, provider_factory=factory)

    with pytest.raises(BaseException) as exc_info:  # noqa: B017 - the SDK may wrap it in a group
        async with asyncio.timeout(10):
            async with Client(server) as client:
                await client.list_tools()

    assert contains_exception(exc_info.value, FactoryFailure)
    factory.assert_called_once_with(settings)


@pytest.mark.asyncio
async def test_default_factory_builds_ccad_provider(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[CCADProvider] = []
    original_init = CCADProvider.__init__

    def recording_init(self: CCADProvider, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": [{"id": "real-model"}]})
        )
        original_init(self, *args, **kwargs)
        created.append(self)

    monkeypatch.setattr(CCADProvider, "__init__", recording_init)

    async with Client(create_server(settings)) as client:
        result = await client.call_tool("ccad_list_models", {})

    assert result.structured_content == {"provider": "ccad", "models": ["real-model"]}
    assert len(created) == 1


# --- Discovery -----------------------------------------------------------------------


async def list_tools(server) -> dict[str, Any]:
    async with Client(server) as client:
        return {tool.name: tool for tool in (await client.list_tools()).tools}


@pytest.mark.asyncio
async def test_server_exposes_only_the_two_tools(server) -> None:
    assert set(await list_tools(server)) == {"ccad_list_models", "ccad_delegate"}


@pytest.mark.asyncio
async def test_list_models_takes_no_arguments_and_is_read_only(server) -> None:
    tool = (await list_tools(server))["ccad_list_models"]

    assert tool.input_schema.get("properties", {}) == {}
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.open_world_hint is True


@pytest.mark.asyncio
async def test_delegate_is_annotated_as_sending_data_to_an_external_service(server) -> None:
    annotations = (await list_tools(server))["ccad_delegate"].annotations

    assert annotations.read_only_hint is False
    assert annotations.destructive_hint is False
    assert annotations.idempotent_hint is False
    assert annotations.open_world_hint is True


@pytest.mark.asyncio
async def test_delegate_schema_exposes_only_model_task_context(server) -> None:
    tool = (await list_tools(server))["ccad_delegate"]

    schema = tool.input_schema
    assert set(schema["properties"]) == {"model", "task", "context"}
    assert set(schema["required"]) == {"model", "task"}
    assert schema["properties"]["model"]["maxLength"] == MAX_MODEL_ID_CHARS
    assert schema["properties"]["task"]["minLength"] == 1
    assert schema["properties"]["task"]["maxLength"] == MAX_TASK_CHARS
    assert DELEGATE_DESCRIPTION_SENTENCE in tool.description


def test_server_module_does_not_depend_on_the_openai_sdk() -> None:
    tree = ast.parse(Path(server_module.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert "openai" not in imported
    assert "httpx" not in imported


# --- ccad_list_models ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_models_returns_ids_from_provider(server, provider: MagicMock) -> None:
    provider.list_models.return_value = ["dynamic-1", "dynamic-2", "dynamic-3"]

    async with Client(server) as client:
        result = await client.call_tool("ccad_list_models", {})

    assert result.is_error is False
    assert result.structured_content == {
        "provider": "ccad",
        "models": ["dynamic-1", "dynamic-2", "dynamic-3"],
    }
    provider.list_models.assert_awaited_once_with()


# --- ccad_delegate -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delegate_forwards_model_task_and_context(server, provider: MagicMock) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "ccad_delegate",
            {"model": "model-b", "task": "Revisá esta función.", "context": "def f(): pass"},
        )

    assert result.is_error is False
    provider.create_chat_completion.assert_awaited_once_with(
        model="model-b",
        messages=build_delegation_messages("Revisá esta función.", "def f(): pass"),
    )


@pytest.mark.asyncio
async def test_delegate_returns_answer_and_metadata(server, provider: MagicMock) -> None:
    provider.create_chat_completion.return_value = ChatResult(
        model="model-a",
        content="Hallazgos: ...",
        finish_reason="length",
        usage=ChatUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
    )

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", {"model": "model-a", "task": "Analizá."})

    assert result.is_error is False
    assert result.structured_content == {
        "provider": "ccad",
        "model": "model-a",
        "content": "Hallazgos: ...",
        "finish_reason": "length",
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }


@pytest.mark.asyncio
async def test_delegate_without_context_uses_placeholder(server, provider: MagicMock) -> None:
    async with Client(server) as client:
        await client.call_tool(
            "ccad_delegate", {"model": "model-a", "task": "Tarea", "context": " "}
        )

    messages = provider.create_chat_completion.await_args.kwargs["messages"]
    assert messages == build_delegation_messages("Tarea", None)
    assert NO_CONTEXT_NOTE in messages[1]["content"]


def test_build_delegation_messages_structure() -> None:
    messages = build_delegation_messages("La tarea", "El contexto")

    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[0]["content"] == DELEGATE_SYSTEM_PROMPT
    assert "<tarea>\nLa tarea\n</tarea>" in messages[1]["content"]
    assert "<contexto>\nEl contexto\n</contexto>" in messages[1]["content"]


def test_system_prompt_states_the_delegation_rules() -> None:
    for fragment in (
        "exclusivamente la tarea",
        "No afirmes haber inspeccionado archivos, ejecutado comandos",
        "hechos",
        "supuestos",
        "limitaciones",
        "accionables",
        "No inventes",
    ):
        assert fragment in DELEGATE_SYSTEM_PROMPT


# --- Input validation ----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments",
    [
        {"task": "Tarea"},
        {"model": "", "task": "Tarea"},
        {"model": "   ", "task": "Tarea"},
        {"model": "model-a"},
        {"model": "model-a", "task": ""},
        {"model": "model-a", "task": " \n\t "},
        {"model": "m" * (MAX_MODEL_ID_CHARS + 1), "task": "Tarea"},
        {"model": "model-a", "task": "t" * (MAX_TASK_CHARS + 1)},
        {"model": "model-a", "task": "Tarea", "context": "c" * (MAX_CONTEXT_CHARS + 1)},
    ],
)
async def test_delegate_rejects_invalid_arguments(
    server, provider: MagicMock, arguments: dict[str, Any]
) -> None:
    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", arguments)

    assert result.is_error is True
    provider.create_chat_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_delegate_accepts_inputs_at_the_limits(server, provider: MagicMock) -> None:
    arguments = {
        "model": "m" * MAX_MODEL_ID_CHARS,
        "task": "t" * MAX_TASK_CHARS,
        "context": "c" * MAX_CONTEXT_CHARS,
    }

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", arguments)

    assert result.is_error is False
    provider.create_chat_completion.assert_awaited_once()


@pytest.mark.asyncio
async def test_extra_connection_arguments_do_not_reach_provider(
    server, provider: MagicMock
) -> None:
    async with Client(server) as client:
        await client.call_tool(
            "ccad_delegate",
            {
                "model": "model-a",
                "task": "Tarea",
                "base_url": "https://evil.test/api",
                "api_key": "attacker-key",
            },
        )

    sent = provider.create_chat_completion.await_args.kwargs
    assert set(sent) == {"model", "messages"}
    assert "evil.test" not in json.dumps(sent)
    assert "attacker-key" not in json.dumps(sent)


# --- Error handling (provider contract) ------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(ProviderErrorKind))
async def test_provider_errors_become_tool_errors(
    server, provider: MagicMock, kind: ProviderErrorKind
) -> None:
    provider.create_chat_completion.side_effect = ProviderError(kind, f"Mensaje seguro {kind}.")

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", {"model": "model-x", "task": "Tarea"})

    assert result.is_error is True
    assert f"Mensaje seguro {kind}." in result_text(result)
    hint = "Consultá ccad_list_models" in result_text(result)
    assert hint is (kind is ProviderErrorKind.MODEL_NOT_FOUND)


@pytest.mark.asyncio
async def test_list_models_provider_error_becomes_tool_error(server, provider: MagicMock) -> None:
    provider.list_models.side_effect = ProviderError(
        ProviderErrorKind.AUTHENTICATION, "CCAD rechazó la credencial (HTTP 401).", status_code=401
    )

    async with Client(server) as client:
        result = await client.call_tool("ccad_list_models", {})

    assert result.is_error is True
    assert "CCAD rechazó la credencial (HTTP 401)." in result_text(result)


@pytest.mark.asyncio
async def test_unexpected_exceptions_are_not_disguised(server, provider: MagicMock) -> None:
    provider.create_chat_completion.side_effect = RuntimeError("bug in adapter")

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", {"model": "model-a", "task": "Tarea"})

    # The SDK reports a crash generically to the client and logs the traceback on stderr.
    assert result.is_error is True
    assert "bug in adapter" not in result_text(result)


# --- End to end: MCP client -> server -> CCADProvider -> mocked HTTP --------------------


TASK_SECRET = "TASK-SECRET-text"
CONTEXT_SECRET = "CONTEXT-SECRET-text"
ANSWER_SECRET = "ANSWER-SECRET-text"


def e2e_server(settings: Settings, handler: Callable[[httpx.Request], httpx.Response]):
    requests: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    def factory(factory_settings: Settings) -> CCADProvider:
        return CCADProvider(factory_settings, transport=httpx.MockTransport(recording))

    return create_server(settings, provider_factory=factory), requests


def chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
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
        },
    )


def read_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(BODY_SECRET)


E2E_RESPONSES = {
    "ok": lambda request: chat_response(ANSWER_SECRET),
    "401": lambda request: httpx.Response(
        401, json={"detail": f"{BODY_SECRET} Bearer {FAKE_API_KEY}"}
    ),
    "404": lambda request: httpx.Response(404, json={"detail": BODY_SECRET}),
    "429": lambda request: httpx.Response(429, json={"detail": BODY_SECRET}),
    "500": lambda request: httpx.Response(500, text=BODY_SECRET),
    "307": lambda request: httpx.Response(
        307, headers={"location": "http://evil.test/collect"}, text=BODY_SECRET
    ),
    "timeout": read_timeout,
    "empty": lambda request: chat_response("   "),
}

E2E_ARGUMENTS = {"model": "model-a", "task": TASK_SECRET, "context": CONTEXT_SECRET}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(E2E_RESPONSES))
async def test_e2e_delegate_never_exposes_secrets(
    settings: Settings,
    case: str,
    restore_logging: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    configure_logging("DEBUG")  # the most verbose configuration a user can choose
    logging.getLogger().addHandler(caplog.handler)
    caplog.handler.setLevel(logging.DEBUG)
    server, requests = e2e_server(settings, E2E_RESPONSES[case])

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", E2E_ARGUMENTS)

    text = result_text(result)
    assert result.is_error is (case != "ok")
    assert [request.url.host for request in requests] == ["chat.ccad.unc.edu.ar"]
    assert "ccad_delegate start model=model-a" in caplog.text
    for secret in (FAKE_API_KEY, BODY_SECRET, "Bearer"):
        assert secret not in text
    for secret in (FAKE_API_KEY, BODY_SECRET, TASK_SECRET, CONTEXT_SECRET, ANSWER_SECRET):
        assert secret not in caplog.text


@pytest.mark.asyncio
async def test_e2e_sdk_debug_logging_would_expose_prompts(
    settings: Settings, restore_logging: None, caplog: pytest.LogCaptureFixture
) -> None:
    """Control: without configure_logging, the OpenAI SDK logs request bodies at DEBUG."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger("openai").setLevel(logging.DEBUG)
    server, _ = e2e_server(settings, E2E_RESPONSES["ok"])

    async with Client(server) as client:
        await client.call_tool("ccad_delegate", E2E_ARGUMENTS)

    assert TASK_SECRET in caplog.text


@pytest.mark.asyncio
async def test_e2e_list_models_and_delegate(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/models":
            return httpx.Response(200, json={"data": [{"id": "model-a"}, {"id": "model-b"}]})
        return chat_response("Propuesta concreta.")

    server, requests = e2e_server(settings, handler)

    async with Client(server) as client:
        models = await client.call_tool("ccad_list_models", {})
        answer = await client.call_tool("ccad_delegate", {"model": "model-b", "task": "Tarea"})

    assert models.structured_content == {"provider": "ccad", "models": ["model-a", "model-b"]}
    assert answer.structured_content["content"] == "Propuesta concreta."
    assert [str(request.url) for request in requests] == [
        f"{CCAD_API}/models",
        f"{CCAD_API}/chat/completions",
    ]
    assert json.loads(requests[1].content)["model"] == "model-b"


@pytest.mark.asyncio
async def test_e2e_model_not_found_suggests_listing_models(settings: Settings) -> None:
    server, _ = e2e_server(settings, E2E_RESPONSES["404"])

    async with Client(server) as client:
        result = await client.call_tool("ccad_delegate", {"model": "model-x", "task": "Tarea"})

    assert result.is_error is True
    assert "El modelo 'model-x' no existe" in result_text(result)
    assert "Consultá ccad_list_models" in result_text(result)
