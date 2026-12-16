# Especificación inicial del repositorio — LLM Bridge

- **Estado:** especificación inicial; H0 implementado parcialmente
- **Fecha:** 16 de diciembre de 2026
- **Versión del documento:** 0.1

## 1. Identidad del repositorio

| Campo | Definición |
|---|---|
| Nombre | `llm-bridge` |
| Descripción corta | Local MCP bridge to external LLM providers, starting with CCAD UNC. |
| Lenguaje principal | Python |
| Versión mínima | Python 3.12 |
| Gestión de dependencias | `uv` |
| Licencia | MIT |
| Estado inicial | MVP en diseño |

## 2. Objetivo funcional

Publicar un servidor MCP local que ofrezca herramientas para descubrir y consultar modelos disponibles en el CCAD UNC. El servidor mantiene la credencial del proveedor en el entorno donde se ejecuta y no la expone a los clientes MCP.

## 3. Usuarios y actores

- **Operador/desarrollador:** instala el proyecto, configura credenciales y actualiza el entorno.
- **Cliente MCP:** aplicación local que inicia el proceso LLM Bridge y descubre sus herramientas.
- **Proveedor CCAD:** API externa que autentica las solicitudes y devuelve modelos/respuestas.

No existe una base de usuarios propia ni autenticación multiusuario dentro del MVP.

## 4. Estructura objetivo

```text
llm-bridge/
├── .github/
│   └── workflows/
│       └── ci.yml
├── docs/
│   ├── ARCHITECTURE.md
│   ├── REPOSITORY_SPEC.md
│   └── adr/
│       └── 0001-initial-decisions.md
├── src/
│   └── llm_bridge/
│       ├── __init__.py
│       ├── __main__.py
│       ├── config.py
│       ├── logging_config.py
│       ├── mcp_server.py
│       ├── providers/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   └── ccad.py
│       ├── schemas/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   └── chat.py
│       └── services/
│           ├── __init__.py
│           └── chat_service.py
├── tests/
│   ├── unit/
│   │   ├── test_config.py
│   │   ├── test_ccad_provider.py
│   │   └── test_chat_validation.py
│   ├── contract/
│   │   └── test_ccad_api_contract.py
│   └── integration/
│       └── test_ccad_live.py
├── .env.example
├── .gitignore
├── LICENSE
├── README.md
├── pyproject.toml
└── uv.lock
```

La estructura es un objetivo de organización, no implica que todos los módulos deban crearse vacíos desde el primer commit. Se agregarán conforme cada módulo tenga una responsabilidad implementada y pruebas.

## 5. Responsabilidad de módulos

| Módulo | Responsabilidad |
|---|---|
| `config.py` | Cargar y validar variables de entorno. |
| `logging_config.py` | Configurar logs sin datos sensibles. |
| `mcp_server.py` | Crear servidor MCP y registrar herramientas. |
| `providers/base.py` | Contrato del proveedor. |
| `providers/ccad.py` | Implementación HTTP/SDK específica del CCAD. |
| `schemas/models.py` | Tipos normalizados para el catálogo. |
| `schemas/chat.py` | Esquemas de mensajes, parámetros y respuesta. |
| `services/chat_service.py` | Validar modelo y coordinar una solicitud de chat. |
| `__main__.py` | Punto de entrada del proceso local. |

## 6. Dependencias

Dependencias de ejecución propuestas:

- `mcp[cli]` — SDK oficial de MCP para Python, línea mayor 2.
- `openai` — cliente para la API compatible con OpenAI del CCAD.
- `pydantic-settings` — configuración tipada desde entorno.

Dependencias de desarrollo propuestas:

- `pytest` y `pytest-asyncio` — pruebas.
- `respx` — simulación de llamadas HTTP realizadas por HTTPX, si resulta compatible con la pila HTTP elegida.
- `ruff` — lint y formato.

Las versiones exactas se resolverán y fijarán en `uv.lock` durante el primer ciclo de implementación. No actualizar dependencias mayores automáticamente sin ejecutar la suite de pruebas.

## 7. Configuración de entorno

Archivo `.env.example` esperado:

```dotenv
# Required: API key generated from the CCAD Open WebUI profile.
CCAD_API_KEY=

# Optional. Default: https://chat.ccad.unc.edu.ar/api
CCAD_BASE_URL=https://chat.ccad.unc.edu.ar/api

# Optional request timeout in seconds.
CCAD_TIMEOUT_SECONDS=90

# Optional: DEBUG, INFO, WARNING, ERROR
LLM_BRIDGE_LOG_LEVEL=INFO
```

`.env.example` es seguro para versionar porque no contiene secretos. El archivo `.env` real debe estar ignorado por Git.

## 8. Contrato de herramientas MCP

### `ccad_list_models`

- Parámetros: ninguno.
- Efecto: realiza una consulta de lectura al catálogo de CCAD.
- Resultado: lista normalizada de IDs y nombres/metadata disponible.
- Errores esperados: credencial inválida, proveedor no disponible, timeout o respuesta no válida.

### `ccad_chat`

- Parámetros:
  - `model_id`: string, requerido.
  - `messages`: lista no vacía de `{role, content}`; roles permitidos `system`, `user`, `assistant`.
  - `temperature`: number opcional, validado según rango soportado.
  - `max_tokens`: integer positivo opcional.
- Efecto: genera una respuesta usando el modelo CCAD seleccionado.
- Resultado: texto de respuesta, modelo, proveedor y metadatos disponibles.
- Restricciones: no acepta API keys, URL base, headers HTTP, archivos ni cuerpo JSON arbitrario.

## 9. Convenciones de desarrollo

- Usar type hints en interfaces y funciones públicas.
- Preferir funciones pequeñas y módulos con responsabilidad única.
- Separar el protocolo MCP de la integración HTTP con CCAD.
- No crear abstracciones para proveedores hipotéticos; definir solo el contrato mínimo necesario.
- Mantener errores tipados o normalizados en la frontera del adaptador.
- No capturar excepciones genéricas para ocultar fallos inesperados.
- Mantener pruebas unitarias independientes de red y credenciales.
- Documentar decisiones técnicas relevantes mediante ADRs.
- Escribir comentarios para explicar decisiones no obvias, no para repetir el código.

## 10. Comandos previstos

Una vez creado `pyproject.toml`:

```bash
# Instalar dependencias fijadas
uv sync --all-groups

# Ejecutar pruebas
uv run pytest

# Revisar formato y lint
uv run ruff check .
uv run ruff format --check .

# Ejecutar servidor (el comando definitivo se fijará al implementar el entry point)
uv run python -m llm_bridge
```

El servidor MCP debe escribir el protocolo únicamente por STDIO. Los logs y mensajes de diagnóstico deben ir a STDERR para no corromper el canal MCP.

## 11. Pruebas y CI

La CI debe ejecutarse en GitHub Actions para Windows, Linux y macOS cuando sea razonable, o al menos Linux y Windows en el primer incremento. Debe:

1. Instalar la versión de Python definida por el proyecto.
2. Instalar dependencias usando `uv.lock`.
3. Ejecutar `ruff check` y verificación de formato.
4. Ejecutar pruebas unitarias y de contrato.
5. No requerir `CCAD_API_KEY`.
6. No llamar a la API real del CCAD.

La prueba `test_ccad_live.py` debe estar marcada como integración y omitirse en CI por defecto. No imprimir ni adjuntar secretos a los logs de CI.

## 12. Git y versionado

- Rama principal: `main`.
- Commits pequeños, descriptivos y enfocados.
- Convención sugerida: Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`).
- No incorporar `.env`, tokens, respuestas reales, historiales de chat ni datos personales.
- Tags semánticos para releases (`v0.1.0`, etc.) una vez que exista una versión utilizable.

## 13. Licencia MIT

El repositorio se publicará bajo MIT. Antes de hacerlo público debe añadirse `LICENSE` con el texto estándar y completar el titular de copyright. Verificar también que las dependencias elegidas tengan licencias compatibles y mantener los avisos requeridos.

## 14. Hitos iniciales

| Hito | Resultado verificable |
|---|---|
| H0 — Bootstrap | Paquete instalable, `uv.lock`, lint y CI mínimos. |
| H1 — CCAD provider | `list_models` y `chat` funcionan en pruebas de contrato. |
| H2 — MCP STDIO | Cliente MCP descubre e invoca las dos herramientas. |
| H3 — Validación real | Prueba manual con credencial CCAD local; ningún secreto en logs. |
| H4 — Documentación | README explica instalación, configuración y registro en cliente MCP. |

## 15. Criterio de cierre del primer release

La primera versión `0.1.0` podrá publicarse cuando se cumplan los criterios de aceptación del MVP definidos en `ARCHITECTURE.md`, se hayan probado los pasos de instalación desde un clon limpio y el repositorio no contenga credenciales ni datos privados.

## 16. Estado de H0 — Bootstrap

Se incorporaron `pyproject.toml`, `.python-version`, el paquete `src/llm_bridge`, configuración tipada y pruebas unitarias, además del workflow inicial de GitHub Actions. La suite de configuración pasó localmente.

La generación de `uv.lock` debe completarse desde un entorno con acceso a PyPI mediante `uv lock`; el entorno de preparación no tenía resolución DNS hacia los índices externos. El lockfile no debe fabricarse manualmente. Una vez generado y versionado, CI debe exigir instalaciones bloqueadas (`uv sync --locked`).
