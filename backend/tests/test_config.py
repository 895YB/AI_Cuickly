import pytest

from app.core.config import Settings


def test_cors_origins_parse_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://app.example.com")
    assert Settings(_env_file=None).cors_origins == [
        "http://localhost:5173",
        "https://app.example.com",
    ]


def test_unknown_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_production_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "LOG_JSON": "true",
        "APP_ENV": "production",
        "AUTH_PROVIDER": "workos",
        "WORKOS_CLIENT_ID": "client_x",
        "WORKOS_API_KEY": "sk_x",
        "SESSION_SECRET": "p" * 48,
        "COOKIE_SECURE": "true",
    }.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)
    assert settings.log_json is True
    assert settings.is_production
