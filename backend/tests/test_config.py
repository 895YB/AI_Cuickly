import pytest

from app.core.config import Settings


def test_cors_origins_parse_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://app.example.com")
    assert Settings().cors_origins == ["http://localhost:5173", "https://app.example.com"]


def test_unknown_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(ValueError):
        Settings()


def test_env_file_example_values_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_JSON", "true")
    monkeypatch.setenv("APP_ENV", "production")
    settings = Settings()
    assert settings.log_json is True
    assert settings.is_production
