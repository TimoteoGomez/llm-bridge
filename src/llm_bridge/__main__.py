"""Entry point: ``uv run python -m llm_bridge`` starts the MCP server over STDIO.

stdout carries the MCP protocol; diagnostics go to stderr through logging.
"""

from __future__ import annotations

import logging
import sys

from pydantic import ValidationError

from llm_bridge.config import format_settings_error, load_settings
from llm_bridge.logging_config import configure_logging
from llm_bridge.server import create_server

logger = logging.getLogger("llm_bridge")

#: Exit status for invalid or missing configuration.
EXIT_CONFIG_ERROR = 2


def main() -> int:
    """Load the configuration and serve MCP over STDIO until the client disconnects."""
    configure_logging("INFO")
    try:
        settings = load_settings()
    except ValidationError as exc:
        logger.error(
            "LLM Bridge configuration is missing or invalid:\n%s\n"
            "Set the variables in the process environment or in a local .env file "
            "(see .env.example).",
            format_settings_error(exc),
        )
        return EXIT_CONFIG_ERROR

    configure_logging(settings.llm_bridge_log_level)
    server = create_server(settings)
    logger.info("Starting LLM Bridge MCP server over STDIO")
    server.run(transport="stdio")
    logger.info("LLM Bridge MCP server stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
