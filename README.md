# LLM Bridge

**LLM Bridge** es un servidor MCP local que expone herramientas comunes para consultar modelos de lenguaje a través de proveedores externos. El primer proveedor integrado es el servicio de IA del Centro de Computación de Alto Desempeño (CCAD) de la Universidad Nacional de Córdoba.

> Estado: servidor MCP STDIO con dos herramientas (`ccad_list_models`, `ccad_delegate`) implementado y probado con CCAD simulado; prueba con CCAD real pendiente.

## Objetivo del MVP

Permitir que clientes compatibles con MCP —por ejemplo, Claude Code o herramientas de desarrollo locales— descubran los modelos habilitados en CCAD y envíen consultas a un modelo seleccionado, sin exponer la clave de CCAD al cliente.

## Capacidades

Claude Code es el agente principal y orquestador. LLM Bridge le permite delegar una tarea acotada a un modelo de CCAD —una segunda opinión, una revisión de código, el análisis independiente de un error, la comparación de alternativas— y recibir la respuesta para evaluarla.

| Herramienta | Argumentos | Resultado |
|---|---|---|
| `ccad_list_models` | ninguno | `{"provider": "ccad", "models": [...]}` con los identificadores reales devueltos por CCAD. |
| `ccad_delegate` | `model` (obligatorio), `task` (obligatorio), `context` (opcional) | `{"provider", "model", "content", "finish_reason", "usage"}`; `finish_reason: "length"` indica respuesta truncada. |

Límites de entrada de `ccad_delegate` (caracteres, definidos en `src/llm_bridge/server.py`): `model` ≤ 256, `task` 1–20 000, `context` ≤ 100 000. Los espacios iniciales y finales se descartan.

Puntos clave:

- **MCP conecta Claude Code con el modelo externo.** Claude Code invoca las herramientas; LLM Bridge traduce cada invocación a una solicitud Chat Completions a CCAD.
- **Cada invocación es una consulta independiente.** No hay memoria compartida entre llamadas: Claude Code debe incluir en `context` todo lo pertinente (código, errores, requisitos).
- **Claude Code conserva la orquestación.** Decide qué delegar, aporta el contexto, evalúa la respuesta y decide qué hacer con ella.
- **El modelo delegado no actúa por su cuenta.** No tiene acceso al repositorio, a archivos, a herramientas ni a URLs; solo recibe la tarea y el contexto, y su mensaje de sistema le pide distinguir hechos, supuestos y limitaciones sin inventar información.
- **La clave CCAD permanece local.** Se lee del entorno o de `.env` en el proceso del servidor; ninguna herramienta acepta claves, URLs ni parámetros de conexión.
- **No es un agente autónomo** en esta versión: no hay bucle de agente, planificación ni ejecución de herramientas externas.

## Requisitos

- Python 3.12 o superior.
- [`uv`](https://docs.astral.sh/uv/).
- Una API key de CCAD para las pruebas de integración posteriores.

## Desarrollo local

```powershell
# Clonar el repositorio
git clone https://github.com/TimoteoGomez/llm-bridge.git
cd llm-bridge

# Instalar Python 3.12 si todavía no está disponible
uv python install 3.12

# Crear el entorno e instalar dependencias desde uv.lock (incluye el grupo dev)
uv sync --locked

# Ejecutar verificaciones
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

## Configuración local

Copiar `.env.example` a `.env` en la raíz del repositorio y completar `CCAD_API_KEY`. El archivo `.env` está excluido de Git.

La configuración tipada está disponible en `llm_bridge.config.Settings` y valida:

- `CCAD_API_KEY` (obligatoria; se maneja como `SecretStr`). Debe ser ASCII imprimible, sin espacios ni caracteres de control; un valor vacío —como el de `.env.example` sin completar— se rechaza al iniciar.
- `CCAD_BASE_URL` (opcional; por defecto `https://chat.ccad.unc.edu.ar/api`). Debe usar HTTPS y el host `chat.ccad.unc.edu.ar`; se rechazan credenciales embebidas, query strings, fragmentos y puertos distintos de 443. Así la clave no puede enviarse a otro destino por una configuración incorrecta.
- `CCAD_TIMEOUT_SECONDS` (opcional; por defecto `90`, debe ser mayor que `0` y como máximo `600`).
- `LLM_BRIDGE_LOG_LEVEL` (opcional; `DEBUG`, `INFO`, `WARNING` o `ERROR`).

No compartas ni subas tu clave API. Para pruebas locales, usá una variable de entorno o un `.env` que permanezca sin seguimiento por Git.

## Ejecución

```powershell
uv run python -m llm_bridge
```

El servidor usa STDIO: espera mensajes MCP por stdin y no imprime nada en stdout fuera del protocolo. Los logs van a stderr. Normalmente no se ejecuta a mano, sino que lo lanza el cliente MCP.

`.env` se busca en el directorio de trabajo del proceso; por eso los ejemplos siguientes usan `uv --directory <repo>`, que ejecuta el comando desde la raíz del repositorio.

Si falta `CCAD_API_KEY` o la configuración es inválida, el proceso termina con código 2 e informa en stderr qué variable falla, sin mostrar valores.

### Verificación con MCP Inspector

[MCP Inspector](https://github.com/modelcontextprotocol/inspector) requiere Node.js (`npx`). Desde la raíz del repositorio:

```powershell
npx @modelcontextprotocol/inspector uv run python -m llm_bridge
```

En la interfaz web: conectar, abrir **Tools**, ejecutar `ccad_list_models` y luego `ccad_delegate` con un identificador de la lista. Esto sí consulta a CCAD con la clave local.

`uv run mcp dev` también lanza el Inspector, pero requiere el extra `mcp[cli]`, que este proyecto no instala.

### Conectar Claude Code

No se modifica ninguna configuración automáticamente. Para registrar el servidor en la instalación local de Claude Code (alcance `local`: solo vos, en el proyecto donde ejecutás el comando):

```powershell
claude mcp add llm-bridge -- uv --directory <ruta-absoluta-a-llm-bridge> run python -m llm_bridge
```

- Reemplazá `<ruta-absoluta-a-llm-bridge>` por la ruta de tu clon; no la escribas en archivos versionados.
- No pases la clave con `-e CCAD_API_KEY=...`: quedaría guardada en la configuración de Claude Code. Dejala en el `.env` del repositorio o en el entorno del sistema.
- Evitá `--scope project` con rutas personales: escribe un `.mcp.json` pensado para compartirse.

Verificación: `claude mcp list` debe mostrar `llm-bridge` conectado; dentro de Claude Code, `/mcp` lista sus herramientas. Para quitarlo: `claude mcp remove llm-bridge`.

## Decisiones iniciales

- **Nombre del repositorio:** `llm-bridge`.
- **Lenguaje:** Python 3.12 o superior.
- **Protocolo de integración:** Model Context Protocol (MCP), SDK oficial Python v2.
- **Transporte inicial:** STDIO, para ejecución local.
- **Proveedor inicial:** CCAD UNC (API compatible con OpenAI Chat Completions).
- **Dependencias y entorno:** `uv` con `uv.lock` versionado.
- **Pruebas:** `pytest`.
- **Calidad de código:** `ruff`.
- **Licencia:** MIT.
- **Persistencia:** ninguna en el MVP.
- **Despliegue:** local; sin Docker ni hosting en esta etapa.

## Documentación

- [Arquitectura](docs/ARCHITECTURE.md)
- [Especificación inicial del repositorio](docs/REPOSITORY_SPEC.md)
- [ADR-0001: decisiones iniciales](docs/adr/0001-initial-decisions.md)
- [H0 — Bootstrap](docs/H0_BOOTSTRAP.md)

## Proveedor CCAD

Configuración prevista:

- URL base: `https://chat.ccad.unc.edu.ar/api`
- Listado de modelos: `GET /api/models`
- Chat completions: `POST /api/chat/completions`
- Autenticación: `Authorization: Bearer <CCAD_API_KEY>`

Los identificadores de modelos se consultan dinámicamente. No se deben codificar nombres de modelos como valores permanentes.

## Estado del trabajo

| Área | Estado |
|---|---|
| Decisiones iniciales | Definidas |
| Arquitectura | Documentada |
| Especificación del repositorio | Documentada |
| H0: configuración, paquete y CI | Implementado localmente; validación remota pendiente |
| Implementación del adaptador CCAD | Implementado |
| Servidor MCP STDIO (`ccad_list_models`, `ccad_delegate`) | Implementado; probado con CCAD simulado |
| Pruebas de integración con CCAD | Pendiente |
| Configuración de clientes MCP | Documentada (manual) |

## Seguridad

Nunca subir claves API, archivos `.env`, tokens ni credenciales a GitHub. Usar `.env` local o variables de entorno y mantener `.env` fuera del control de versiones. Todo lo que se envía a `ccad_delegate` (tarea y contexto) se transmite al servicio CCAD: no incluyas secretos ni datos confidenciales.

Controles actuales:

- `CCAD_BASE_URL` restringida a `https://chat.ccad.unc.edu.ar` (sin credenciales, query, fragmento ni puertos no estándar).
- `CCAD_API_KEY` validada al iniciar; los errores de configuración nombran la variable sin mostrar su valor.
- Sin reintentos automáticos (`max_retries=0`): una generación con timeout ambiguo no se repite a escondidas.
- Sin redirecciones HTTP: una respuesta 3xx de CCAD se informa como error en lugar de reenviar la tarea y el contexto a otro destino.
- Las variables `OPENAI_CUSTOM_HEADERS`, `OPENAI_ORG_ID` y `OPENAI_PROJECT_ID` del entorno no se convierten en cabeceras enviadas a CCAD.
- Las herramientas no aceptan claves, URLs ni parámetros de conexión.
- `ccad_delegate` no se declara de solo lectura (`read_only_hint=false`, `open_world_hint=true`) porque transmite datos a un servicio externo.
- Los errores devueltos a Claude Code indican categoría y código HTTP, nunca claves, cabeceras ni cuerpos de respuesta.
- Los logs (stderr) registran herramienta, modelo, tamaños y duración, nunca prompts ni respuestas. Los loggers de `openai`, `httpx` y `httpcore` quedan en `WARNING` o más alto incluso con `LLM_BRIDGE_LOG_LEVEL=DEBUG`, porque en DEBUG registran el contenido de las solicitudes.

## Licencia

MIT. Consultá el archivo `LICENSE`.

## Fuentes técnicas

- [Documentación de IA del CCAD](https://wiki.ccad.unc.edu.ar/servicios/llm.html)
- [API de Open WebUI](https://docs.openwebui.com/reference/api/)
- [MCP Python SDK v2](https://py.sdk.modelcontextprotocol.io/v2/)
- [Instalación del SDK MCP](https://py.sdk.modelcontextprotocol.io/get-started/installation/)
- [uv en GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/)
