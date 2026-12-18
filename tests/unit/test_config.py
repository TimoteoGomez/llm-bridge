"""Tests for environment-based configuration."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from llm_bridge.config import Settings, format_settings_error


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
    monkeypatch.setenv("CCAD_BASE_URL", "https://chat.ccad.unc.edu.ar/custom-api/")
    monkeypatch.setenv("CCAD_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("LLM_BRIDGE_LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.ccad_base_url == "https://chat.ccad.unc.edu.ar/custom-api"
    assert settings.ccad_timeout_seconds == 45.0
    assert settings.llm_bridge_log_level == "DEBUG"


def test_settings_require_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)

    with pytest.raises(ValidationError, match="ccad_api_key"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://chat.ccad.unc.edu.ar/api", "https://chat.ccad.unc.edu.ar/api"),
        ("https://chat.ccad.unc.edu.ar/api/", "https://chat.ccad.unc.edu.ar/api"),
        ("https://chat.ccad.unc.edu.ar", "https://chat.ccad.unc.edu.ar"),
        ("https://chat.ccad.unc.edu.ar:443/api", "https://chat.ccad.unc.edu.ar:443/api"),
        ("HTTPS://CHAT.CCAD.UNC.EDU.AR/api", "HTTPS://CHAT.CCAD.UNC.EDU.AR/api"),
    ],
)
def test_settings_accept_official_https_base_url(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    expected: str,
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    settings = Settings(_env_file=None, ccad_base_url=url)

    assert settings.ccad_base_url == expected


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("/relative/path", "absolute HTTPS URL"),
        ("not-a-url", "absolute HTTPS URL"),
        ("ftp://chat.ccad.unc.edu.ar/api", "absolute HTTPS URL"),
        ("http://chat.ccad.unc.edu.ar/api", "absolute HTTPS URL"),
        ("https://example.test/api", "host must be chat.ccad.unc.edu.ar"),
        ("https://ccad.unc.edu.ar/api", "host must be chat.ccad.unc.edu.ar"),
        ("https://chat.ccad.unc.edu.ar.evil.test/api", "host must be chat.ccad.unc.edu.ar"),
        ("https://evil.chat.ccad.unc.edu.ar/api", "host must be chat.ccad.unc.edu.ar"),
        ("https://chat.ccad.unc.edu.ar./api", "host must be chat.ccad.unc.edu.ar"),
        ("https://user:pass@chat.ccad.unc.edu.ar/api", "must not embed credentials"),
        ("https://chat.ccad.unc.edu.ar@evil.test/api", "must not embed credentials"),
        ("https://chat.ccad.unc.edu.ar/api?x=1", "query string or fragment"),
        ("https://chat.ccad.unc.edu.ar/api?", "query string or fragment"),
        ("https://chat.ccad.unc.edu.ar/api#frag", "query string or fragment"),
        ("https://chat.ccad.unc.edu.ar:8443/api", "standard HTTPS port"),
        ("https://chat.ccad.unc.edu.ar:80/api", "standard HTTPS port"),
        ("https://chat.ccad.unc.edu.ar:notaport/api", "invalid port"),
        ("https://chat.ccad.unc.edu.ar\\@evil.test/api", "backslash"),
        ("https://chat.ccad.unc.edu.ar/api\n", "whitespace"),
        (" https://chat.ccad.unc.edu.ar/api", "whitespace"),
    ],
)
def test_settings_reject_invalid_base_url(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    reason: str,
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    with pytest.raises(ValidationError, match="CCAD_BASE_URL") as exc_info:
        Settings(_env_file=None, ccad_base_url=url)

    assert reason in str(exc_info.value)


def test_settings_error_summary_does_not_echo_url_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ccad_base_url="https://user:hunter2@chat.ccad.unc.edu.ar/api")

    summary = format_settings_error(exc_info.value)
    assert "CCAD_BASE_URL" in summary
    assert "hunter2" not in summary


@pytest.mark.parametrize(
    "api_key",
    [
        "",
        "   ",
        "\t\n",
        " SECRET-LEADING-SPACE",
        "SECRET-TRAILING-SPACE ",
        "SECRET INNER SPACE",
        "SECRET-NEWLINE\nX",
        "SECRET-NUL\x00X",
        "SECRET-ESC\x1bX",
        "SECRET-NON-ASCII-ñ",
    ],
)
def test_settings_reject_unusable_api_key_without_revealing_it(
    monkeypatch: pytest.MonkeyPatch,
    api_key: str,
) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ccad_api_key=api_key)

    summary = format_settings_error(exc_info.value)
    assert summary.startswith("- CCAD_API_KEY: ")
    for text in (summary, str(exc_info.value), repr(exc_info.value)):
        assert "SECRET" not in text


def test_settings_reject_env_example_copied_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)
    env_example = Path(__file__).resolve().parents[2] / ".env.example"

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=env_example)

    assert "CCAD_API_KEY" in format_settings_error(exc_info.value)


def test_settings_accept_printable_ascii_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)

    settings = Settings(_env_file=None, ccad_api_key="sk-abc_DEF.123~!")

    assert settings.ccad_api_key.get_secret_value() == "sk-abc_DEF.123~!"


def test_validation_error_text_hides_rejected_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCAD_API_KEY", "test-token")

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ccad_base_url="https://user:hunter2@chat.ccad.unc.edu.ar/api")

    assert "hunter2" not in str(exc_info.value)


def test_settings_error_summary_names_missing_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCAD_API_KEY", raising=False)

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)

    assert format_settings_error(exc_info.value) == "- CCAD_API_KEY: Field required"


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
