import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.security import hash_token, new_token, sign, unsign
from app.tenancy.permissions import ROLE_PERMISSIONS, Permission, Role, permissions_for

SECRET = "s" * 40


def test_tokens_are_random_and_only_hashes_are_stored() -> None:
    a, b = new_token(), new_token()
    assert a != b and len(a) >= 40
    assert hash_token(a) == hash_token(a) and len(hash_token(a)) == 64
    assert hash_token(a) != a


def test_signed_values_round_trip() -> None:
    assert (
        unsign(sign("state|/app", SECRET, now=1000), SECRET, max_age_s=60, now=1030) == "state|/app"
    )


@pytest.mark.parametrize(
    "tamper",
    [
        lambda v: v[:-2] + ("AA" if not v.endswith("AA") else "BB"),  # signature
        lambda v: "eA" + v[2:],  # payload
        lambda v: v.replace(".", ""),  # structure
    ],
)
def test_tampered_values_are_rejected(tamper) -> None:  # type: ignore[no-untyped-def]
    signed = sign("state|/app", SECRET, now=1000)
    assert unsign(tamper(signed), SECRET, max_age_s=60, now=1001) is None


def test_expired_and_wrong_secret_are_rejected() -> None:
    signed = sign("v", SECRET, now=1000)
    assert unsign(signed, SECRET, max_age_s=60, now=1061) is None
    assert unsign(signed, "x" * 40, max_age_s=60, now=1001) is None


@pytest.mark.parametrize("env", ["staging", "production"])
def test_dev_login_is_refused_in_shared_environments(env: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_PROVIDER=dev"):
        Settings(_env_file=None, app_env=env, auth_provider="dev")


def test_production_requires_real_secret_and_secure_cookies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SESSION_SECRET")
    base = {
        "app_env": "production",
        "auth_provider": "workos",
        "workos_client_id": "c",
        "workos_api_key": SecretStr("k"),
        "frontend_url": "https://cairn.example.test",
        "cors_origins": ["https://cairn.example.test"],
        "workos_redirect_uri": "https://cairn.example.test/api/v1/auth/callback",
    }
    with pytest.raises(ValidationError, match="SESSION_SECRET must be set"):
        Settings(_env_file=None, **base, cookie_secure=True)
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(_env_file=None, **base, session_secret=SecretStr("x" * 40), cookie_secure=False)
    ok = Settings(_env_file=None, **base, session_secret=SecretStr("x" * 40), cookie_secure=True)
    assert ok.is_production


def test_workos_requires_credentials() -> None:
    with pytest.raises(ValidationError, match="WORKOS_CLIENT_ID"):
        Settings(_env_file=None, auth_provider="workos")


def test_role_permissions() -> None:
    assert ROLE_PERMISSIONS[Role.OWNER] == frozenset(Permission)
    viewer = permissions_for("viewer")
    assert Permission.DIRECTORY_READ in viewer
    assert (
        not {Permission.DIRECTORY_WRITE, Permission.MEMBERS_WRITE, Permission.AUDIT_READ} & viewer
    )
    assert Permission.AUDIT_READ in permissions_for("finance")
    assert Permission.MEMBERS_WRITE not in permissions_for("finance")
    assert permissions_for("superuser") == frozenset()
