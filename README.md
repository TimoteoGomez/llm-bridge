# LLM Bridge

**LLM Bridge** es un servidor MCP local que expone herramientas comunes para consultar modelos de lenguaje a través de proveedores externos. El primer proveedor integrado será el servicio de IA del Centro de Computación de Alto Desempeño (CCAD) de la Universidad Nacional de Córdoba.

> Estado: H0 — bootstrap implementado; integración CCAD y servidor MCP pendientes.

## Objetivo del MVP

Permitir que clientes compatibles con MCP —por ejemplo, Claude Desktop o herramientas de desarrollo locales— descubran los modelos habilitados en CCAD y envíen consultas a un modelo seleccionado, sin exponer la clave de CCAD al cliente.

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

# Resolver dependencias y generar uv.lock en el primer uso
uv lock

# Crear el entorno e instalar dependencias (incluye el grupo dev)
uv sync --locked

# Ejecutar verificaciones
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

## Configuración local

Copiar `.env.example` a `.env` y completar `CCAD_API_KEY` cuando se implemente el adaptador CCAD. El archivo `.env` está excluido de Git.

La configuración tipada está disponible en `llm_bridge.config.Settings` y valida:

- `CCAD_API_KEY` (obligatoria; se maneja como `SecretStr`).
- `CCAD_BASE_URL` (opcional; por defecto `https://chat.ccad.unc.edu.ar/api`).
- `CCAD_TIMEOUT_SECONDS` (opcional; por defecto `90`, debe ser mayor que `0` y como máximo `600`).
- `LLM_BRIDGE_LOG_LEVEL` (opcional; `DEBUG`, `INFO`, `WARNING` o `ERROR`).

No compartas ni subas tu clave API. Para pruebas locales, usá una variable de entorno o un `.env` que permanezca sin seguimiento por Git.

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
| Implementación del adaptador CCAD | Pendiente |
| Servidor MCP STDIO | Pendiente |
| Pruebas de integración con CCAD | Pendiente |
| Configuración de clientes MCP | Pendiente |

## Seguridad

Nunca subir claves API, archivos `.env`, tokens ni credenciales a GitHub. Usar `.env` local o variables de entorno y mantener `.env` fuera del control de versiones. Las llamadas futuras a `ccad_chat` transmitirán el contenido de los mensajes al servicio CCAD.

## Licencia

MIT. Consultá el archivo `LICENSE`.

## Fuentes técnicas

- [Documentación de IA del CCAD](https://wiki.ccad.unc.edu.ar/servicios/llm.html)
- [API de Open WebUI](https://docs.openwebui.com/reference/api/)
- [MCP Python SDK v2](https://py.sdk.modelcontextprotocol.io/v2/)
- [Instalación del SDK MCP](https://py.sdk.modelcontextprotocol.io/get-started/installation/)
- [uv en GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/)
