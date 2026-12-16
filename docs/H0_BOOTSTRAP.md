# H0 — Bootstrap

## Resultado del incremento

H0 incorpora la base mínima del proyecto sin implementar todavía el adaptador CCAD ni el servidor MCP:

- metadatos de paquete y dependencias declaradas en `pyproject.toml`;
- versión de Python de desarrollo fijada en `.python-version`;
- configuración tipada mediante Pydantic Settings;
- protección del secreto con `SecretStr`;
- lectura de variables de entorno y archivo `.env` local;
- pruebas unitarias de configuración;
- Ruff para lint y formato;
- workflow de GitHub Actions para Linux, Windows y macOS.

## Validación local ejecutada en el entorno de preparación

| Verificación | Resultado |
|---|---|
| Python | 3.13.5; cumple `requires-python = ">=3.12"` |
| Pruebas unitarias | 8 pasaron |
| Compilación sintáctica | Correcta (`compileall`) |
| Ruff | Pendiente de ejecutar en CI |
| Resolución de dependencias | Bloqueada en este entorno por falta de resolución DNS hacia PyPI/GitHub |
| `uv.lock` | No generado; debe generarse con `uv lock` en un entorno con acceso a PyPI |

La imposibilidad de resolver dependencias no se debe a un error del proyecto: el entorno de preparación no pudo acceder a los índices externos. No se incluye un `uv.lock` inventado o incompleto.

## Primeros comandos tras extraer el paquete

Desde la raíz del repositorio:

```powershell
uv python install 3.12
uv lock
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Comprobar que `uv.lock` se haya creado y agregarlo al commit del bootstrap. Después de incluirlo, se puede endurecer el workflow de CI para exigir `uv sync --locked` en cada ejecución.

## Límites del alcance

No se han agregado todavía:

- llamadas de red al CCAD;
- herramientas MCP;
- servidor STDIO;
- configuración de Claude Desktop;
- almacenamiento ni historial.

Estos elementos pertenecen a los hitos siguientes.
