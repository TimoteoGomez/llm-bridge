"""Logging setup that keeps stdout free for the MCP STDIO protocol."""

from __future__ import annotations

import logging
import sys

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# The OpenAI SDK logs full request options (including chat messages) at DEBUG,
# and httpx/httpcore log request details. Keep them at WARNING or above so that
# prompts and responses never reach the logs, whatever LLM_BRIDGE_LOG_LEVEL is.
_QUIET_LOGGERS = ("openai", "httpx", "httpcore")


def configure_logging(level: str = "INFO") -> None:
    """Send all log records to stderr at ``level``.

    STDIO servers use stdout as the protocol channel, so nothing else may be
    written there. Calling this again replaces the previous configuration.
    """
    logging.basicConfig(level=level, format=LOG_FORMAT, stream=sys.stderr, force=True)
    quiet_level = max(logging.WARNING, logging.getLevelName(level))
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(quiet_level)
