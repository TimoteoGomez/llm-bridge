"""MCP server that lets the main agent delegate bounded tasks to CCAD models.

Claude Code (or any MCP client) remains the orchestrator: it decides what to
delegate, supplies all context explicitly and evaluates the answer. Each
``ccad_delegate`` call is a single, independent chat completion. The delegated
model gets no tools, files or URLs and there is no memory between calls.
"""

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StringConstraints

from llm_bridge import __version__
from llm_bridge.config import Settings
from llm_bridge.providers.base import ChatMessage, ChatResult, ProviderError, ProviderErrorKind
from llm_bridge.providers.ccad import CCADProvider

logger = logging.getLogger(__name__)

# --- Input limits -----------------------------------------------------------
# Character counts (not tokens), checked by the tool input schema before any
# request reaches CCAD. They keep a single delegation well inside the context
# window of typical CCAD models (~100k characters is roughly 25k tokens).
# Adjust here if CCAD's models or usage policies call for different values.
MAX_MODEL_ID_CHARS = 256
MAX_TASK_CHARS = 20_000
MAX_CONTEXT_CHARS = 100_000

SERVER_NAME = "llm-bridge"

SERVER_INSTRUCTIONS = (
    "LLM Bridge permite consultar modelos del CCAD UNC. Usá ccad_list_models para obtener "
    "identificadores de modelo vigentes y ccad_delegate para pedir un análisis independiente "
    "de una tarea acotada. Cada invocación es independiente: incluí todo el contexto necesario. "
    "Evaluá la respuesta antes de utilizarla. El contenido enviado se transmite al servicio CCAD."
)

LIST_MODELS_DESCRIPTION = (
    "Listá los identificadores de los modelos de CCAD disponibles para la credencial configurada "
    "localmente en el servidor. Usá uno de estos identificadores como `model` en ccad_delegate."
)

DELEGATE_DESCRIPTION = (
    "Delegá una tarea técnica acotada a un modelo de CCAD y recibí su análisis independiente. "
    "El modelo externo no tiene acceso al repositorio ni ejecuta herramientas. "
    "El agente principal debe evaluar la respuesta antes de utilizarla.\n\n"
    "Cada invocación es una consulta independiente, sin memoria de llamadas anteriores: incluí en "
    "`context` el código, los errores, las restricciones y los requisitos pertinentes. Usá un "
    "identificador devuelto por ccad_list_models en `model`. Todo el contenido se envía al "
    "servicio CCAD: no incluyas secretos ni datos confidenciales. Si `finish_reason` es "
    '"length", la respuesta quedó truncada.'
)

DELEGATE_SYSTEM_PROMPT = """\
Sos un modelo consultado por un agente de software principal, que orquesta el trabajo y \
evaluará tu respuesta antes de utilizarla. Recibís una única tarea técnica acotada.

Reglas:
1. Resolvé exclusivamente la tarea recibida, usando solo la tarea y el contexto incluidos en \
este mensaje. No existe memoria de consultas anteriores.
2. No tenés acceso al repositorio, a archivos, a herramientas, a Internet ni a la ejecución de \
comandos. No afirmes haber inspeccionado archivos, ejecutado comandos o verificado resultados \
que no figuren en el contexto recibido.
3. Distinguí explícitamente entre hechos (respaldados por el contexto recibido), supuestos \
(inferencias propias) y limitaciones (lo que no se puede determinar con la información \
disponible).
4. Si falta contexto, decilo e indicá qué información adicional se necesita. No inventes APIs, \
archivos, versiones, resultados ni datos.
5. Devolvé hallazgos y propuestas concretas, accionables y priorizadas.

Respondé en el mismo idioma en que está escrita la tarea."""

NO_CONTEXT_NOTE = (
    "(El agente principal no proporcionó contexto adicional. Si la tarea lo requiere, indicá qué "
    "información falta en lugar de suponerla.)"
)

ModelId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MODEL_ID_CHARS),
    Field(description="Identificador exacto de un modelo devuelto por ccad_list_models."),
]
TaskText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TASK_CHARS),
    Field(
        description=(
            "Descripción de la tarea delegada: qué se pide, el resultado esperado y los criterios "
            f"de evaluación. Máximo {MAX_TASK_CHARS} caracteres."
        )
    ),
]
ContextText = Annotated[
    str | None,
    StringConstraints(strip_whitespace=True, max_length=MAX_CONTEXT_CHARS),
    Field(
        description=(
            "Información necesaria para resolver la tarea (código, errores, requisitos). El modelo "
            f"no ve nada más. Opcional; máximo {MAX_CONTEXT_CHARS} caracteres."
        )
    ),
]


class ModelList(BaseModel):
    """Models available on CCAD for the configured credential."""

    provider: str = "ccad"
    models: list[str]


class TokenUsage(BaseModel):
    """Token usage reported by CCAD, when available."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class DelegationResult(BaseModel):
    """Independent analysis returned by the delegated CCAD model."""

    provider: str = "ccad"
    model: str = Field(description="Model that produced the answer, as reported by CCAD.")
    content: str = Field(description="Text answer of the delegated model.")
    finish_reason: str | None = Field(
        default=None, description='Why generation stopped; "length" means the answer is truncated.'
    )
    usage: TokenUsage | None = None


@dataclass(frozen=True)
class AppContext:
    """Resources shared by all requests during the server's lifetime."""

    provider: CCADProvider


ProviderFactory = Callable[[Settings], CCADProvider]


def build_delegation_messages(task: str, context: str | None) -> list[ChatMessage]:
    """Build the chat messages for a delegated task."""
    context_block = context if context else NO_CONTEXT_NOTE
    user_content = f"<tarea>\n{task}\n</tarea>\n\n<contexto>\n{context_block}\n</contexto>"
    return [
        {"role": "system", "content": DELEGATE_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _tool_error(exc: ProviderError, *, tool: str) -> ToolError:
    """Turn a provider failure into a ToolError the calling agent can act on.

    ``ProviderError`` messages are safe by contract (no credentials, headers or
    response bodies); only the error category and status are logged.
    """
    logger.warning("%s failed: kind=%s status=%s", tool, exc.kind, exc.status_code)
    message = str(exc)
    if exc.kind is ProviderErrorKind.MODEL_NOT_FOUND:
        message += " Consultá ccad_list_models para obtener identificadores vigentes."
    return ToolError(message)


def _delegation_result(result: ChatResult) -> DelegationResult:
    usage = None
    if result.usage is not None:
        usage = TokenUsage(
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            total_tokens=result.usage.total_tokens,
        )
    return DelegationResult(
        model=result.model,
        content=result.content,
        finish_reason=result.finish_reason,
        usage=usage,
    )


def create_server(
    settings: Settings,
    *,
    provider_factory: ProviderFactory = CCADProvider,
) -> MCPServer[AppContext]:
    """Create the LLM Bridge MCP server.

    The provider is created when the server starts serving (lifespan) and
    closed when it stops. The URL and credentials come only from ``settings``;
    no tool argument can change them.
    """

    @asynccontextmanager
    async def lifespan(_server: MCPServer[AppContext]) -> AsyncIterator[AppContext]:
        provider = provider_factory(settings)
        logger.info("CCAD provider ready")
        try:
            yield AppContext(provider=provider)
        finally:
            await provider.close()
            logger.info("CCAD provider closed")

    server: MCPServer[AppContext] = MCPServer(
        SERVER_NAME,
        version=__version__,
        instructions=SERVER_INSTRUCTIONS,
        lifespan=lifespan,
        log_level=settings.llm_bridge_log_level,
    )

    @server.tool(
        name="ccad_list_models",
        title="Listar modelos de CCAD",
        description=LIST_MODELS_DESCRIPTION,
        # Only reads the catalogue; no user content leaves the machine.
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def ccad_list_models(ctx: Context[AppContext]) -> ModelList:
        provider = ctx.request_context.lifespan_context.provider
        started = time.perf_counter()
        try:
            models = await provider.list_models()
        except ProviderError as exc:
            raise _tool_error(exc, tool="ccad_list_models") from exc
        logger.info(
            "ccad_list_models ok models=%d duration=%.2fs",
            len(models),
            time.perf_counter() - started,
        )
        return ModelList(models=models)

    @server.tool(
        name="ccad_delegate",
        title="Delegar tarea a un modelo de CCAD",
        description=DELEGATE_DESCRIPTION,
        # The task and context are sent to an external service (CCAD), so the tool
        # is not declared read-only: clients that auto-approve read-only tools
        # must still ask. It changes nothing locally, hence not destructive.
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    async def ccad_delegate(
        model: ModelId,
        task: TaskText,
        ctx: Context[AppContext],
        context: ContextText = None,
    ) -> DelegationResult:
        provider = ctx.request_context.lifespan_context.provider
        messages = build_delegation_messages(task, context or None)
        logger.info(
            "ccad_delegate start model=%s task_chars=%d context_chars=%d",
            model,
            len(task),
            len(context or ""),
        )
        started = time.perf_counter()
        try:
            chat = await provider.create_chat_completion(model=model, messages=messages)
        except ProviderError as exc:
            raise _tool_error(exc, tool="ccad_delegate") from exc
        result = _delegation_result(chat)
        logger.info(
            "ccad_delegate ok model=%s finish_reason=%s answer_chars=%d duration=%.2fs",
            result.model,
            result.finish_reason,
            len(result.content),
            time.perf_counter() - started,
        )
        return result

    return server
