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
        "FRONTEND_URL": "https://cairn.example.test",
        "CORS_ORIGINS": "https://cairn.example.test",
        "WORKOS_REDIRECT_URI": "https://cairn.example.test/api/v1/auth/callback",
    }.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)
    assert settings.log_json is True
    assert settings.is_production


PRODUCTION = {
    "APP_ENV": "production",
    "AUTH_PROVIDER": "workos",
    "WORKOS_CLIENT_ID": "client_x",
    "WORKOS_API_KEY": "sk_x",
    "SESSION_SECRET": "p" * 48,
    "COOKIE_SECURE": "true",
    "FRONTEND_URL": "https://cairn.example.test",
    "CORS_ORIGINS": "https://cairn.example.test",
    "WORKOS_REDIRECT_URI": "https://cairn.example.test/api/v1/auth/callback",
}


@pytest.mark.parametrize(
    ("key", "value", "reason"),
    [
        ("AUTH_PROVIDER", "dev", "AUTH_PROVIDER=dev"),
        ("SESSION_SECRET", "short", "at least 32"),
        ("COOKIE_SECURE", "false", "COOKIE_SECURE"),
    ],
)
def test_production_refuses_unsafe_settings(
    monkeypatch: pytest.MonkeyPatch, key: str, value: str, reason: str
) -> None:
    for k, v in {**PRODUCTION, key: value}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(ValueError, match=reason):
        Settings(_env_file=None)


def test_a_blank_master_key_means_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    # .env.example ships CREDENTIALS_MASTER_KEY= ; a fresh checkout must still start.
    monkeypatch.setenv("CREDENTIALS_MASTER_KEY", "")
    assert Settings(_env_file=None).credentials_master_key is None


def test_production_still_requires_the_master_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in {**PRODUCTION, "CREDENTIALS_MASTER_KEY": " "}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(ValueError, match="CREDENTIALS_MASTER_KEY must be set"):
        Settings(_env_file=None)
