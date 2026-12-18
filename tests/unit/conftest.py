"""Shared fixtures for unit tests."""

import logging
from collections.abc import Iterator

import pytest

from llm_bridge.logging_config import _QUIET_LOGGERS


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """Undo ``configure_logging`` (it reconfigures the root logger with ``force=True``)."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    quiet = {name: logging.getLogger(name).level for name in _QUIET_LOGGERS}
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    for name, quiet_level in quiet.items():
        logging.getLogger(name).setLevel(quiet_level)
