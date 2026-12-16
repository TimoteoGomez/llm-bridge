# LLM Bridge

**LLM Bridge** es un servidor MCP local que expone herramientas comunes para consultar modelos de lenguaje a través de proveedores externos. El primer proveedor integrado será el servicio de IA del Centro de Computación de Alto Desempeño (CCAD) de la Universidad Nacional de Córdoba.

> Estado: diseño inicial aprobado; implementación todavía no iniciada.

## Objetivo del MVP

Permitir que clientes compatibles con MCP —por ejemplo, Claude Desktop o herramientas de desarrollo locales— descubran los modelos habilitados en CCAD y envíen consultas a un modelo seleccionado, sin exponer la clave de CCAD al cliente.

## Decisiones iniciales

- **Nombre del repositorio:** `llm-bridge`.
- **Lenguaje:** Python 3.12 o superior.
- **Protocolo de integración:** Model Context Protocol (MCP).
- **Transporte inicial:** STDIO, para ejecución local.
- **Proveedor inicial:** CCAD UNC (Open WebUI API compatible con OpenAI).
- **Dependencias y entorno:** `uv`.
- **Pruebas:** `pytest`.
- **Licencia:** MIT.
- **Persistencia:** ninguna en el MVP.
- **Despliegue:** local; sin Docker ni hosting en esta etapa.

## Documentación

- [Arquitectura](docs/ARCHITECTURE.md)
- [Especificación inicial del repositorio](docs/REPOSITORY_SPEC.md)
- [ADR-0001: decisiones iniciales](docs/adr/0001-initial-decisions.md)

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
| Implementación del adaptador CCAD | Pendiente |
| Servidor MCP STDIO | Pendiente |
| Pruebas automatizadas | Pendiente |
| Configuración de clientes MCP | Pendiente |

## Seguridad

Nunca subir claves API, archivos `.env`, tokens ni credenciales a GitHub. Usar `.env` local o variables de entorno y mantener `.env` fuera del control de versiones.

## Licencia

MIT. El archivo `LICENSE` contiene el texto estándar y usa `LLM Bridge contributors` como titular inicial; se puede ajustar al crear el repositorio público.

## Fuentes técnicas

- [Documentación de IA del CCAD](https://wiki.ccad.unc.edu.ar/servicios/llm.html)
- [API de Open WebUI](https://docs.openwebui.com/reference/api/)
- [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/v2/)
- [Ejecución de servidores MCP](https://py.sdk.modelcontextprotocol.io/v2/run/)
