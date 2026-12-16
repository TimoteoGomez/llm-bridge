# ADR-0001: Decisiones iniciales de LLM Bridge

- **Estado:** Aceptado
- **Fecha:** 16 de diciembre de 2026

## Contexto

Se quiere construir un servicio reutilizable para permitir que clientes y agentes compatibles con MCP consulten modelos externos. El primer uso será acceder al catálogo y a la API de modelos del CCAD UNC. El repositorio deberá poder publicarse en GitHub y ejecutarse en más de un entorno de desarrollo.

## Decisiones

1. **Nombre:** `llm-bridge`.
2. **Licencia:** MIT.
3. **Lenguaje:** Python 3.12+.
4. **SDK MCP:** SDK oficial `mcp` para Python, línea mayor v2.
5. **Transporte del MVP:** STDIO local.
6. **Primer proveedor:** CCAD UNC.
7. **Cliente del proveedor:** SDK oficial de OpenAI apuntando a la URL base del CCAD, por compatibilidad con Chat Completions.
8. **Gestión de dependencias:** `uv` y `uv.lock`.
9. **Persistencia:** no se agrega base de datos ni almacenamiento de conversaciones.
10. **Despliegue:** sin hosting ni contenedores durante el MVP.

## Consecuencias

- Cada computadora desde la que se use el servidor tendrá que clonar el repositorio, instalar dependencias y configurar su propia variable `CCAD_API_KEY`.
- El transporte STDIO evita abrir puertos de red y simplifica la seguridad del primer incremento.
- La arquitectura mantendrá separadas las herramientas MCP y el adaptador CCAD para permitir incorporar otros proveedores en el futuro.
- Cuando se necesite una única instancia remota accesible desde varias computadoras, se agregará Streamable HTTP y autenticación adecuada como una etapa separada.
- GitHub almacenará el código y la documentación, pero no ejecutará el servidor por sí mismo.

## Alternativas consideradas

### Streamable HTTP desde el MVP

Se descarta inicialmente porque requiere exponer un servicio HTTP y diseñar autenticación de red antes de validar la conexión básica con CCAD. Se mantiene como evolución compatible con el SDK.

### FastMCP como dependencia separada

Se prioriza el SDK oficial de MCP para Python, actualmente documentado en la línea v2, para reducir una dependencia adicional y alinearse con el protocolo oficial. Se revisará si una abstracción de mayor nivel aporta valor durante la implementación.

### Multi-proveedor en el MVP

Se descarta para limitar el riesgo y verificar primero una integración completa de extremo a extremo con CCAD.

## Referencias

- https://wiki.ccad.unc.edu.ar/servicios/llm.html
- https://py.sdk.modelcontextprotocol.io/v2/
- https://py.sdk.modelcontextprotocol.io/v2/run/
