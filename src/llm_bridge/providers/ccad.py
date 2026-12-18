"""CCAD provider integration.

This module is the only place that knows about the OpenAI SDK: it interprets
CCAD responses and translates SDK errors into the provider-neutral contract in
``llm_bridge.providers.base``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import openai
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from openai.types.chat import ChatCompletion

from llm_bridge.config import Settings
from llm_bridge.providers.base import (
    ChatMessage,
    ChatResult,
    ChatUsage,
    ProviderError,
    ProviderErrorKind,
)

#: Variables that ``AsyncOpenAI`` (openai 2.x) reads in its constructor and turns
#: into headers sent with every request. They belong to other OpenAI setups and
#: may carry secrets, so they must never reach CCAD.
INHERITED_HEADER_ENV_VARS = ("OPENAI_CUSTOM_HEADERS", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID")


@contextmanager
def _hide_inherited_header_env() -> Iterator[None]:
    """Hide ``INHERITED_HEADER_ENV_VARS`` while ``AsyncOpenAI`` is constructed.

    The SDK reads them only in its constructor, so hiding them for that
    synchronous call is enough; they are restored immediately afterwards and
    the process environment is left unchanged.
    """
    saved = {name: os.environ.pop(name) for name in INHERITED_HEADER_ENV_VARS if name in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


class CCADProvider:
    """Client adapter for the CCAD OpenAI-compatible API."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Create the client. ``transport`` replaces the network layer in tests."""
        self._timeout_seconds = settings.ccad_timeout_seconds
        # Redirects are not followed: httpx drops the Authorization header on a
        # cross-origin redirect, but a 307/308 would still resend the task and
        # context to the new location, even over plain HTTP.
        http_client = DefaultAsyncHttpxClient(
            timeout=settings.ccad_timeout_seconds,
            follow_redirects=False,
            transport=transport,
        )
        with _hide_inherited_header_env():
            self._client = AsyncOpenAI(
                base_url=settings.ccad_base_url,
                api_key=settings.ccad_api_key.get_secret_value(),
                timeout=settings.ccad_timeout_seconds,
                # Generation requests are not idempotent: a hidden retry after an
                # ambiguous timeout could duplicate work and usage on CCAD.
                max_retries=0,
                http_client=http_client,
            )

    async def list_models(self) -> list[str]:
        """Return model identifiers available from CCAD."""
        # The raw body is parsed here: the SDK's page parser crashes with an
        # AttributeError on a non-JSON 200 response (e.g. an HTML page).
        try:
            raw = await self._client.models.with_raw_response.list()
        except openai.APIError as exc:
            raise self._translate_error(exc) from exc
        return _model_ids(raw.content)

    async def create_chat_completion(
        self,
        *,
        model: str,
        messages: list[ChatMessage],
    ) -> ChatResult:
        """Create a chat completion using a CCAD model and return its text answer."""
        try:
            response = await self._client.chat.completions.create(
                model=model,
                messages=messages,
            )
        except openai.APIError as exc:
            raise self._translate_error(exc, model=model) from exc
        return _chat_result(response, requested_model=model)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.close()

    def _translate_error(self, exc: openai.APIError, *, model: str | None = None) -> ProviderError:
        """Map an OpenAI SDK error to a ``ProviderError``.

        Messages carry only the category, the HTTP status and, when relevant,
        the requested model id: never credentials, headers or response bodies.
        """
        status = getattr(exc, "status_code", None)
        kind: ProviderErrorKind
        if isinstance(exc, openai.APITimeoutError):
            kind = ProviderErrorKind.TIMEOUT
            message = (
                f"CCAD no respondió dentro del tiempo límite ({self._timeout_seconds:g} s, "
                "CCAD_TIMEOUT_SECONDS). La solicitud no se reintentó automáticamente y CCAD "
                "podría haberla procesado igualmente."
            )
        elif isinstance(exc, openai.APIConnectionError):
            kind = ProviderErrorKind.CONNECTION
            message = (
                "No se pudo establecer conexión con CCAD. Verificá la red y reintentá más tarde."
            )
        elif isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
            kind = ProviderErrorKind.AUTHENTICATION
            message = (
                f"CCAD rechazó la credencial (HTTP {status}). Verificá CCAD_API_KEY en la "
                "configuración local del servidor y sus permisos sobre el modelo."
            )
        elif isinstance(exc, openai.NotFoundError) and model is not None:
            kind = ProviderErrorKind.MODEL_NOT_FOUND
            message = f"El modelo '{model}' no existe o no está disponible en CCAD (HTTP 404)."
        elif isinstance(exc, openai.NotFoundError):
            kind = ProviderErrorKind.NOT_FOUND
            message = "CCAD no encontró el recurso solicitado (HTTP 404). Verificá CCAD_BASE_URL."
        elif isinstance(exc, openai.RateLimitError):
            kind = ProviderErrorKind.RATE_LIMITED
            message = (
                "CCAD informó que se alcanzó el límite de uso (HTTP 429). Esperá antes de volver "
                "a intentar."
            )
        elif isinstance(exc, openai.BadRequestError | openai.UnprocessableEntityError):
            kind = ProviderErrorKind.INVALID_REQUEST
            message = (
                f"CCAD rechazó la solicitud (HTTP {status}). Verificá que el modelo exista, admita "
                "chat completions y que la tarea y el contexto no excedan su ventana de contexto."
            )
        elif isinstance(exc, openai.InternalServerError):
            kind = ProviderErrorKind.UNAVAILABLE
            message = f"CCAD no está disponible temporalmente (HTTP {status}). Reintentá más tarde."
        elif isinstance(exc, openai.APIStatusError):
            kind = ProviderErrorKind.UNEXPECTED_STATUS
            message = f"CCAD devolvió un estado HTTP inesperado ({status})."
            if 300 <= status < 400:
                message += " Las redirecciones no se siguen."
        elif isinstance(exc, openai.APIResponseValidationError):
            kind = ProviderErrorKind.INVALID_RESPONSE
            message = "CCAD devolvió una respuesta con un formato inesperado."
        else:
            kind = ProviderErrorKind.INVALID_RESPONSE
            message = f"CCAD devolvió un error no clasificado ({type(exc).__name__})."
        return ProviderError(kind, message, status_code=status)


def _model_ids(body: bytes) -> list[str]:
    """Extract model ids from a ``GET /models`` response body."""
    try:
        payload = json.loads(body)
    except ValueError:
        raise ProviderError(
            ProviderErrorKind.INVALID_RESPONSE,
            "CCAD devolvió un listado de modelos que no es JSON. Verificá CCAD_BASE_URL.",
        ) from None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ProviderError(
            ProviderErrorKind.INVALID_RESPONSE,
            "CCAD devolvió un listado de modelos con un formato inesperado.",
        )
    model_ids = [item.get("id") if isinstance(item, dict) else None for item in data]
    if not all(isinstance(model_id, str) and model_id for model_id in model_ids):
        raise ProviderError(
            ProviderErrorKind.INVALID_RESPONSE,
            "CCAD devolvió modelos sin un identificador válido.",
        )
    return model_ids


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _chat_result(response: object, *, requested_model: str) -> ChatResult:
    """Extract the usable text answer from a chat completion response.

    The OpenAI SDK builds responses without validating them, so every field is
    read defensively.
    """
    if not isinstance(response, ChatCompletion):
        raise ProviderError(
            ProviderErrorKind.INVALID_RESPONSE,
            "CCAD devolvió una respuesta de chat con un formato inesperado.",
        )
    choices = getattr(response, "choices", None) or []
    if not choices:
        raise ProviderError(
            ProviderErrorKind.EMPTY_RESPONSE,
            "CCAD devolvió una respuesta sin opciones (choices); no hay texto utilizable.",
        )
    choice = choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    finish_reason = finish_reason if isinstance(finish_reason, str) else None
    content = getattr(getattr(choice, "message", None), "content", None)
    if not isinstance(content, str) or not content.strip():
        raise ProviderError(
            ProviderErrorKind.EMPTY_RESPONSE,
            "CCAD devolvió una respuesta sin contenido textual utilizable "
            f"(finish_reason={finish_reason!r}).",
        )

    usage = getattr(response, "usage", None)
    chat_usage = None
    if usage is not None:
        chat_usage = ChatUsage(
            prompt_tokens=_optional_int(getattr(usage, "prompt_tokens", None)),
            completion_tokens=_optional_int(getattr(usage, "completion_tokens", None)),
            total_tokens=_optional_int(getattr(usage, "total_tokens", None)),
        )
    response_model = getattr(response, "model", None)
    if not isinstance(response_model, str) or not response_model:
        response_model = requested_model
    return ChatResult(
        model=response_model,
        content=content,
        finish_reason=finish_reason,
        usage=chat_usage,
    )
