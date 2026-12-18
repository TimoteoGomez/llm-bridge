"""Tests for the ``python -m llm_bridge`` entry point and logging setup."""

import asyncio
import logging
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from mcp import Client, StdioServerParameters

from llm_bridge import __main__ as entry_point
from llm_bridge.logging_config import configure_logging

ENV_PREFIXES = ("CCAD_", "LLM_BRIDGE_", "OPENAI_")


@pytest.fixture(autouse=True)
def _restore_logging(restore_logging: None) -> None:
    """``main`` and ``configure_logging`` reconfigure the root logger."""


@pytest.fixture
def no_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run from an empty directory so a developer's local .env is never read."""
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith(ENV_PREFIXES):
            monkeypatch.delenv(name)


def test_main_reports_missing_api_key_on_stderr(
    no_dotenv: None, capsys: pytest.CaptureFixture[str]
) -> None:
    with patch.object(entry_point, "create_server") as create_server:
        exit_code = entry_point.main()

    captured = capsys.readouterr()
    assert exit_code == entry_point.EXIT_CONFIG_ERROR
    assert captured.out == ""
    assert "CCAD_API_KEY: Field required" in captured.err
    create_server.assert_not_called()


@pytest.mark.parametrize("api_key", ["", "   ", "SECRET-WITH SPACE"])
def test_main_rejects_unusable_api_key_before_serving(
    no_dotenv: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    api_key: str,
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", api_key)

    with patch.object(entry_point, "create_server") as create_server:
        exit_code = entry_point.main()

    captured = capsys.readouterr()
    assert exit_code == entry_point.EXIT_CONFIG_ERROR
    assert captured.out == ""
    assert "CCAD_API_KEY" in captured.err
    assert "SECRET" not in captured.err
    create_server.assert_not_called()


def test_main_does_not_echo_invalid_settings_values(
    no_dotenv: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "sk-should-not-appear")
    monkeypatch.setenv("CCAD_BASE_URL", "https://user:hunter2@evil.test/api")

    exit_code = entry_point.main()

    captured = capsys.readouterr()
    assert exit_code == entry_point.EXIT_CONFIG_ERROR
    assert captured.out == ""
    assert "CCAD_BASE_URL" in captured.err
    assert "hunter2" not in captured.err
    assert "sk-should-not-appear" not in captured.err


def test_main_runs_server_over_stdio(
    no_dotenv: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "sk-test")
    server = MagicMock()

    with patch.object(entry_point, "create_server", return_value=server) as create_server:
        exit_code = entry_point.main()

    assert exit_code == 0
    settings = create_server.call_args.args[0]
    assert settings.ccad_base_url == "https://chat.ccad.unc.edu.ar/api"
    server.run.assert_called_once_with(transport="stdio")
    assert capsys.readouterr().out == ""


def test_configure_logging_keeps_http_client_loggers_quiet() -> None:
    configure_logging("DEBUG")

    assert logging.getLogger().level == logging.DEBUG
    for name in ("openai", "httpx", "httpcore"):
        assert logging.getLogger(name).level == logging.WARNING


# --- Real STDIO subprocess (no network: no call reaches CCAD) --------------------------


def subprocess_env(**extra: str) -> dict[str, str]:
    env = {name: value for name, value in os.environ.items() if not name.startswith(ENV_PREFIXES)}
    env.update(extra)
    return env


@pytest.mark.asyncio
async def test_stdio_subprocess_serves_the_mcp_protocol(tmp_path: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "llm_bridge"],
        cwd=str(tmp_path),
        env={"CCAD_API_KEY": "sk-fake-stdio-key"},
    )

    async with asyncio.timeout(60):
        async with Client(params) as client:
            tools = await client.list_tools()
            invalid = await client.call_tool("ccad_delegate", {"model": "model-a", "task": " "})

    # Any stray stdout output would have broken the JSON-RPC stream before this point.
    assert {tool.name for tool in tools.tools} == {"ccad_list_models", "ccad_delegate"}
    assert invalid.is_error is True


@pytest.mark.parametrize("env_extra", [{}, {"CCAD_API_KEY": ""}, {"CCAD_API_KEY": "   "}])
def test_stdio_subprocess_exits_cleanly_on_configuration_error(
    tmp_path: Path, env_extra: dict[str, str]
) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "llm_bridge"],
        cwd=tmp_path,
        env=subprocess_env(**env_extra),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == entry_point.EXIT_CONFIG_ERROR
    assert completed.stdout == ""
    assert "CCAD_API_KEY" in completed.stderr
    assert "Traceback" not in completed.stderr
