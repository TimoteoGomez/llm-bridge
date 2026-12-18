# Arquitectura — LLM Bridge

- **Estado:** servidor MCP STDIO implementado (etapa de seguridad inicial y servidor MCP)
- **Fecha:** 18 de diciembre de 2026
- **Versión del documento:** 0.2

## 1. Propósito

LLM Bridge será una capa de integración entre clientes compatibles con Model Context Protocol (MCP) y proveedores de modelos de lenguaje. El objetivo es que un cliente pueda descubrir los modelos habilitados y enviar consultas a ellos mediante herramientas MCP estables, sin implementar por separado la API de cada proveedor.

El MVP integra un único proveedor: el servicio de IA del CCAD de la Universidad Nacional de Córdoba.

LLM Bridge no es, en esta etapa, un sistema de orquestación multiagente. Expone capacidades de acceso a modelos; la decisión de delegar tareas, combinar respuestas o ejecutar revisiones cruzadas queda a cargo del agente cliente o de una futura capa de orquestación.

### 1.1 Claude Code como orquestador

```text
Claude Code (agente principal)          LLM Bridge (proceso local)          CCAD
  decide qué delegar          ──MCP──▶   valida argumentos           ──HTTPS──▶  modelo delegado
  arma task + context         STDIO      arma mensajes system+user    Bearer     responde solo con
  evalúa la respuesta         ◀──────    devuelve texto y metadatos  ◀────────   lo que recibió
```

- **MCP conecta Claude Code con el modelo externo.** Claude Code descubre e invoca las herramientas; LLM Bridge traduce cada invocación a una única solicitud Chat Completions.
- **Cada invocación es una consulta independiente.** No hay sesión, historial ni memoria compartida entre llamadas. El llamante aporta explícitamente todo el contexto pertinente.
- **Claude Code conserva la orquestación.** Elige la tarea y el modelo, decide qué contexto compartir, evalúa la respuesta y decide qué hacer con ella. La descripción de `ccad_delegate` se lo recuerda.
- **El modelo delegado no tiene capacidades propias.** No accede al repositorio, a archivos, a herramientas ni a URLs. Un mensaje de sistema fijo le exige limitarse a la tarea, no afirmar inspecciones o ejecuciones que no ocurrieron, distinguir hechos, supuestos y limitaciones, y no inventar información.
- **La clave CCAD permanece local**, en el proceso del servidor. Ninguna herramienta acepta claves, URLs ni parámetros de conexión.
- **El servidor no es un agente autónomo** en esta versión: no hay bucle de agente, planificación ni ejecución de herramientas.

## 2. Alcance arquitectónico

### Incluido en el MVP

1. Consultar el catálogo vigente de modelos disponibles en CCAD.
2. Enviar una conversación a un modelo elegido del catálogo.
3. Devolver el contenido de la respuesta y metadatos disponibles.
4. Exponer ambas operaciones como herramientas MCP.
5. Ejecutarse localmente mediante transporte STDIO.
6. Mantener la credencial CCAD en el entorno local del proceso, nunca en los argumentos de las herramientas ni en sus respuestas.
7. Probar la lógica con pruebas unitarias y pruebas de integración opcionales.

### Fuera del MVP

- Despliegue remoto, hosting, dominio y TLS.
- Transporte MCP Streamable HTTP.
- OAuth, usuarios, roles o gestión multiusuario.
- Integraciones con OpenAI, Anthropic, Gemini, OpenRouter u otros proveedores.
- Comparación automática, evaluación o enrutamiento entre modelos.
- Orquestación de agentes, ejecución de tareas autónomas o memoria persistente.
- Interfaz web, base de datos, historial de conversaciones o almacenamiento de prompts.
- Carga de archivos, RAG, embeddings, audio e imágenes.
- Docker y Kubernetes.

## 3. Contexto y restricciones del proveedor CCAD

La documentación oficial del CCAD describe una plataforma web basada en Open WebUI y una API compatible con OpenAI. La página de servicios de IA identifica vLLM y Text Embeddings Inference (TEI) como motores de inferencia.

Configuración del adaptador:

| Parámetro | Valor |
|---|---|
| Proveedor | CCAD UNC |
| URL base | `https://chat.ccad.unc.edu.ar/api` |
| Catálogo | `GET /api/models` |
| Generación | `POST /api/chat/completions` |
| Autenticación | Bearer token |
| Variable de entorno | `CCAD_API_KEY` |

El adaptador utilizará el SDK oficial de OpenAI con la `base_url` del CCAD, dado que la API publicada es compatible con el formato Chat Completions. La ruta efectiva para el SDK será `https://chat.ccad.unc.edu.ar/api/chat/completions`.

Los identificadores devueltos por `/api/models` son dinámicos. No se debe asumir que un modelo observado hoy estará disponible mañana ni persistir un catálogo estático como fuente de verdad.

La documentación del CCAD indica que las consultas vía API y sus respuestas no se almacenan como conversaciones, que se registran métricas de consumo y que el contenido no se utiliza para entrenar modelos. También señala que la disponibilidad depende de la infraestructura y no tiene SLA garantizado. El servicio está orientado principalmente a usos educativos, académicos y de investigación.

## 4. Vista lógica

```text
┌──────────────────────────────────────────┐
│ Cliente MCP                              │
│ Claude Code / herramienta local / IDE    │
└────────────────────┬─────────────────────┘
                     │ MCP sobre STDIO
                     ▼
┌──────────────────────────────────────────┐
│ LLM Bridge                               │
│                                          │
│  ┌────────────────────────────────────┐  │
│  │ MCP Server (server.py)             │  │
│  │  - ccad_list_models                │  │
│  │  - ccad_delegate                   │  │
│  │  - lifespan / validación / errores │  │
│  └──────────────────┬─────────────────┘  │
│                     ▼                    │
│  ┌────────────────────────────────────┐  │
│  │ CCAD adapter (providers/ccad.py)   │  │
│  │  - list_models()                   │  │
│  │  - create_chat_completion()        │  │
│  │  - AsyncOpenAI, max_retries=0      │  │
│  └──────────────────┬─────────────────┘  │
└────────────────────┼─────────────────────┘
                     │ HTTPS + Bearer token
                     ▼
┌──────────────────────────────────────────┐
│ CCAD — Open WebUI API                    │
│ /api/models · /api/chat/completions      │
└──────────────────────────────────────────┘
```

## 5. Componentes y responsabilidades

### 5.1 MCP Server

- Registra herramientas y sus esquemas de entrada/salida.
- Valida parámetros antes de invocar al proveedor.
- Traduce errores internos a mensajes de herramienta comprensibles.
- No implementa detalles HTTP específicos de CCAD.
- En el MVP utiliza exclusivamente STDIO.

Se recomienda utilizar el SDK oficial `mcp` para Python, línea mayor v2, en lugar de depender de una abstracción adicional. El SDK oficial documenta soporte para STDIO y Streamable HTTP.

### 5.2 Provider interface

Define el contrato mínimo para un proveedor:

- `list_models()`: devuelve los modelos disponibles.
- `chat(...)`: envía mensajes a un modelo y normaliza la respuesta.

El contrato es una frontera de diseño. El MVP tendrá una sola implementación (`CCADProvider`), pero el resto del sistema no debe depender de clases ni respuestas específicas de Open WebUI.

> Estado actual: el contrato de datos está en `src/llm_bridge/providers/base.py`: `ChatMessage` (entrada), `ChatResult`/`ChatUsage` (salida) y `ProviderError` con una categoría (`ProviderErrorKind`). `CCADProvider` expone `list_models() -> list[str]`, `create_chat_completion(model, messages) -> ChatResult` y `close()`. El servidor MCP solo usa ese contrato y no importa el SDK de OpenAI; una prueba lo verifica. Con un único proveedor todavía no hay una clase base abstracta.

### 5.2.1 Ciclo de vida

El servidor usa el mecanismo `lifespan` de `MCPServer` (SDK MCP Python v2): al comenzar a servir crea una única instancia de `CCADProvider` a partir de la configuración local y la comparte con todas las invocaciones mediante `ctx.request_context.lifespan_context`. Al detenerse cierra el cliente HTTP (`close()`). La configuración se valida antes de iniciar el transporte (`python -m llm_bridge`); si es inválida el proceso termina con código 2 sin abrir la sesión MCP.

### 5.3 CCAD adapter

- Construye el cliente con URL base y API key configuradas localmente.
- Consulta el catálogo dinámico.
- Ejecuta Chat Completions.
- Normaliza las respuestas a esquemas internos (`ChatResult`, lista de IDs) y rechaza las que no tienen formato esperado o texto utilizable.
- Aplica tiempos de espera y transforma errores HTTP/de red en `ProviderError`, cuyo mensaje nunca incluye claves, cabeceras ni cuerpos de respuesta.
- No sigue redirecciones HTTP: una 307/308 reenviaría la tarea y el contexto a otro destino (httpx solo descarta `Authorization`).
- Ignora `OPENAI_CUSTOM_HEADERS`, `OPENAI_ORG_ID` y `OPENAI_PROJECT_ID`: el SDK de OpenAI las lee en su constructor y las convertiría en cabeceras enviadas a CCAD. Se ocultan solo durante esa llamada y el entorno del proceso queda intacto.
- No registra claves, prompts ni contenido de las respuestas.

### 5.4 Configuración

La configuración se lee al iniciar el proceso. Como mínimo:

- `CCAD_API_KEY`: obligatoria.
- `CCAD_BASE_URL`: opcional; por defecto `https://chat.ccad.unc.edu.ar/api`.
- `CCAD_TIMEOUT_SECONDS`: opcional; valor inicial sugerido de 90 segundos.
- `LLM_BRIDGE_LOG_LEVEL`: opcional; por defecto `INFO`.

En el MVP la URL del proveedor se configura mediante entorno, no mediante argumentos enviados por un modelo. No se debe permitir que una llamada MCP indique una URL arbitraria.

## 6. Herramientas MCP del MVP

### 6.1 `ccad_list_models`

**Propósito:** consultar los modelos accesibles con la credencial configurada.

Entrada: sin parámetros.

Salida normalizada, conceptualmente:

```json
{
  "provider": "ccad",
  "models": [
    {
      "id": "<model-id>",
      "name": "<display-name>"
    }
  ]
}
```

El esquema definitivo debe admitir campos opcionales, ya que la metadata puede variar. El ID exacto del modelo se conserva sin transformaciones.

Implementación: la salida actual es `{"provider": "ccad", "models": ["<model-id>", ...]}`, solo con los identificadores tal como los devuelve CCAD.

### 6.2 `ccad_delegate`

> Reemplaza a la herramienta `ccad_chat` propuesta en la versión 0.1. En lugar de recibir una conversación arbitraria, recibe una tarea acotada y arma internamente los mensajes, de modo que el rol del modelo delegado queda fijado por el servidor.

**Propósito:** delegar una tarea técnica acotada a un modelo de CCAD y devolver su análisis independiente al agente principal.

Entrada:

| Argumento | Tipo | Validación |
|---|---|---|
| `model` | string, obligatorio | ID devuelto por `ccad_list_models`; 1–256 caracteres. |
| `task` | string, obligatorio | 1–20 000 caracteres, sin contar espacios iniciales/finales. |
| `context` | string, opcional | ≤ 100 000 caracteres; vacío equivale a ausente. |

Los límites son constantes (`MAX_MODEL_ID_CHARS`, `MAX_TASK_CHARS`, `MAX_CONTEXT_CHARS`) en `src/llm_bridge/server.py`. Se expresan en caracteres y forman parte del esquema de entrada, por lo que el SDK rechaza los argumentos inválidos antes de llamar a CCAD.

Mensajes enviados a CCAD: un mensaje `system` fijo con las reglas del modelo delegado y un mensaje `user` con `<tarea>` y `<contexto>` delimitados. No se envían `temperature`, `max_tokens` ni otros parámetros de generación hasta verificarlos contra la API de CCAD.

Salida: `provider`, `model` (informado por CCAD), `content`, `finish_reason` (`"length"` indica truncamiento) y `usage`, cuando estén disponibles.

Anotaciones MCP: `read_only_hint=false`, `destructive_hint=false`, `idempotent_hint=false`, `open_world_hint=true`. Como la herramienta transmite la tarea y el contexto a un servicio externo, no se declara de solo lectura: un cliente que aprueba automáticamente las herramientas de solo lectura debe seguir pidiendo confirmación. `ccad_list_models` sí es de solo lectura porque no envía contenido del usuario.

La solicitud es no-streaming. El servidor no valida `model` contra el catálogo antes de cada llamada, para evitar una solicitud adicional: un modelo inexistente se informa a partir de la respuesta HTTP 404 de CCAD, con la sugerencia de consultar `ccad_list_models`.

## 7. Flujo de ejecución

### Descubrimiento de modelos

1. El cliente MCP inicia el proceso local.
2. El servidor carga y valida la configuración.
3. El cliente consulta `ccad_list_models`.
4. El adaptador envía `GET /api/models` con Bearer token.
5. El servidor normaliza la respuesta y la entrega al cliente.

### Consulta a un modelo

1. El agente selecciona un `model` obtenido del catálogo.
2. El agente invoca `ccad_delegate` con `task` y, si corresponde, `context`.
3. El SDK valida los argumentos contra el esquema (presencia y longitudes).
4. El servidor arma los mensajes `system` + `user` y el adaptador envía `POST /api/chat/completions`.
5. El servidor extrae el texto de la primera opción; si no hay texto utilizable, devuelve un error.
6. El servidor devuelve el resultado al cliente MCP, que lo evalúa.

## 8. Transporte y evolución de despliegue

### MVP: STDIO local

STDIO es adecuado para este alcance porque el cliente MCP inicia el proceso como subproceso y se comunica mediante entrada/salida estándar. No se abre un puerto de red ni se necesita un servidor público.

Consecuencia operativa: para utilizar LLM Bridge en otra computadora durante esta etapa, hay que clonar el repositorio, instalar sus dependencias, configurar allí `CCAD_API_KEY` y registrar el servidor local en el cliente MCP de esa computadora.

### Evolución: Streamable HTTP remoto

Cuando se requiera un endpoint común para varios equipos, se podrá agregar Streamable HTTP sin cambiar el contrato de las herramientas ni la interfaz del proveedor. Esa etapa requerirá HTTPS, autenticación apropiada, gestión segura de secretos, límites de uso y revisión de exposición pública.

El repositorio no debe asumir que STDIO y HTTP son equivalentes en su modelo de seguridad: en STDIO el proceso es local al host cliente; en HTTP el servicio necesita autenticación y controles de acceso de red.

## 9. Seguridad y privacidad

1. La API key de CCAD se mantiene en una variable de entorno local.
2. `.env` se excluye del control de versiones.
3. `.env.example` contiene solo nombres de variables y valores ficticios/no secretos.
4. La clave nunca se acepta como argumento de una herramienta MCP.
5. La clave nunca se incluye en logs, errores, salidas MCP ni trazas.
6. Las herramientas no aceptan URLs arbitrarias ni cabeceras arbitrarias.
7. El servidor valida el ID de modelo y limita tipos, tamaños y rangos de entrada.
8. Los logs contienen eventos operativos y duración, pero no el contenido de prompts/respuestas.
9. La documentación debe advertir que todo contenido enviado a `ccad_delegate` se transmite al servicio CCAD.
10. No utilizar el servicio para datos sensibles o confidenciales sin verificar antes las políticas institucionales aplicables.
11. `CCAD_BASE_URL` solo admite `https://chat.ccad.unc.edu.ar` (sin credenciales embebidas, query, fragmento ni puertos distintos de 443), para que una configuración incorrecta no envíe la clave a otro destino. Los mensajes de error de configuración no repiten el valor rechazado.
12. Los loggers de `openai`, `httpx` y `httpcore` se mantienen en `WARNING` o más alto, porque en DEBUG registran el contenido de las solicitudes.
13. `CCAD_API_KEY` debe ser ASCII imprimible, no vacía y sin espacios ni caracteres de control. Una clave inválida se rechaza al iniciar (código 2) y los errores de configuración no muestran el valor (`hide_input_in_errors`).
14. El cliente HTTP no sigue redirecciones y no hereda cabeceras de variables `OPENAI_*` (ver 5.3).

## 10. Manejo de errores

El adaptador debe distinguir, como mínimo:

| Caso | Comportamiento esperado |
|---|---|
| API key ausente | Fallar al iniciar con instrucción clara de configuración; no intentar la llamada. |
| HTTP 401/403 | Informar problema de autenticación/autorización sin revelar el token. |
| HTTP 404/modelo inexistente | Informar que el modelo ya no está disponible y sugerir actualizar el catálogo. |
| HTTP 400 | Informar que el proveedor rechazó los parámetros o el formato. |
| HTTP 429 | Informar límite o saturación; no entrar en reintentos agresivos. |
| HTTP 5xx | Informar indisponibilidad temporal del proveedor. |
| Timeout/conectividad | Informar que no se obtuvo respuesta dentro del plazo. |
| Respuesta inesperada | Fallar de forma controlada y registrar solo metadatos técnicos seguros. |

No reintentar automáticamente una solicitud de generación después de un timeout ambiguo: el proveedor podría haber procesado la solicitud y repetirla puede producir consumo duplicado. Los reintentos automáticos, si se incorporan, deberán limitarse a operaciones idempotentes como el listado de modelos.

Implementación actual: el cliente `AsyncOpenAI` se crea con `max_retries=0`. El adaptador CCAD traduce los errores del SDK de OpenAI y las respuestas sin formato esperado o sin texto utilizable a `ProviderError` (categoría, código HTTP y un mensaje seguro, sin claves, cabeceras ni cuerpos de respuesta). El servidor MCP convierte cada `ProviderError` en `ToolError` (resultado MCP con `is_error=True`) y, para un modelo inexistente, sugiere consultar `ccad_list_models`. Las excepciones no previstas no se capturan: el SDK MCP las informa al cliente como un error genérico y registra la traza en stderr.

## 11. Observabilidad

El MVP tendrá logging estructurado básico:

- inicio y cierre del servidor;
- herramienta invocada;
- proveedor y modelo solicitado;
- duración de operación;
- resultado (éxito/error) y clase de error.

No se registrarán API keys, cabeceras de autorización, mensajes, prompts ni respuestas completas.

## 12. Estrategia de pruebas

- **Unitarias:** validación de configuración, normalización de modelos, construcción de mensajes, validación de modelo, traducción de errores.
- **Contrato/adaptador:** cliente HTTP simulado para comprobar rutas, métodos, headers y payloads sin llamar al servicio real.
- **MCP:** descubrir herramientas e invocarlas usando el mecanismo de pruebas del SDK o MCP Inspector.
- **Integración real opcional:** prueba manual o marcada como `integration`, usando una API key local; nunca se ejecuta en CI.
- **CI:** lint y suite unitaria sin secretos ni conexión a CCAD.

## 13. Criterios de aceptación del MVP

El MVP se considera listo cuando:

1. El servidor arranca por STDIO desde un entorno limpio siguiendo el README.
2. Si falta `CCAD_API_KEY`, falla con un error claro y sin imprimir secretos.
3. Un cliente MCP descubre `ccad_list_models` y `ccad_delegate`.
4. `ccad_list_models` devuelve los IDs disponibles en CCAD.
5. `ccad_delegate` permite consultar correctamente un modelo habilitado.
6. Un `model` que no está disponible se informa de manera controlada, con la sugerencia de consultar el catálogo.
7. Los errores de autenticación, límite, timeout y proveedor se informan de manera controlada.
8. La suite unitaria pasa sin credenciales externas.
9. El repositorio no contiene secretos ni datos de uso reales.
10. Se documenta cómo registrar el servidor en al menos un cliente MCP local.

## 14. Referencias

- CCAD UNC, [Inteligencia Artificial](https://wiki.ccad.unc.edu.ar/servicios/llm.html).
- Open WebUI, [API Quickstart](https://docs.openwebui.com/reference/api/).
- Open WebUI, [Completions](https://docs.openwebui.com/reference/api/completions/).
- Model Context Protocol, [Python SDK v2](https://py.sdk.modelcontextprotocol.io/v2/).
- Model Context Protocol, [Running your server](https://py.sdk.modelcontextprotocol.io/v2/run/).
