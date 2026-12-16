"""Tests for environment-based configuration."""

import pytest
from pydantic import SecretStr, ValidationError

from llm_bridge.config import Settings


def test_settings_load_required_key_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    settings = Settings(_env_file=None)

    assert settings.ccad_api_key == SecretStr("test-token")
    assert str(settings.ccad_api_key) == "**********"
    assert settings.ccad_base_url == "https://chat.ccad.unc.edu.ar/api"
    assert settings.ccad_timeout_seconds == 90.0
    assert settings.llm_bridge_log_level == "INFO"


def test_settings_allow_optional_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")
    monkeypatch.setenv("CCAD_BASE_URL", "https://example.test/custom-api/")
    monkeypatch.setenv("CCAD_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("LLM_BRIDGE_LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.ccad_base_url == "https://example.test/custom-api"
    assert settings.ccad_timeout_seconds == 45.0
    assert settings.llm_bridge_log_level == "DEBUG"


def test_settings_require_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)

    with pytest.raises(ValidationError, match="ccad_api_key"):
        Settings(_env_file=None)


@pytest.mark.parametrize("url", ["/relative/path", "ftp://example.test/api", "not-a-url"])
def test_settings_reject_invalid_base_url(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    with pytest.raises(ValidationError, match="CCAD_BASE_URL"):
        Settings(_env_file=None, ccad_base_url=url)


def test_settings_reject_non_positive_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    with pytest.raises(ValidationError, match="ccad_timeout_seconds"):
        Settings(_env_file=None, ccad_timeout_seconds=0)


def test_settings_load_from_dotenv_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CCAD_API_KEY=dotenv-token\nCCAD_TIMEOUT_SECONDS=30\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.ccad_api_key == SecretStr("dotenv-token")
    assert settings.ccad_timeout_seconds == 30.0
