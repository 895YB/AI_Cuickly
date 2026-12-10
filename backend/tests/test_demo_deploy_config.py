"""The public demo's deployment files (render.yaml, frontend/vercel.json) stay consistent with
the application: the Render settings pass the app's own validation as APP_ENV=demo, no secret
is written in them, and Vercel proxies the API to the Render service the Blueprint creates."""

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import SecretStr

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = Path(os.environ.get("RENDER_BLUEPRINT", ROOT / "render.yaml"))
VERCEL = Path(os.environ.get("VERCEL_CONFIG", ROOT / "frontend" / "vercel.json"))

if not (BLUEPRINT.exists() and VERCEL.exists()):
    if os.environ.get("CI"):
        raise RuntimeError("render.yaml and frontend/vercel.json must exist")
    pytest.skip("deployment files not mounted in this container", allow_module_level=True)

blueprint: dict[str, Any] = yaml.safe_load(BLUEPRINT.read_text(encoding="utf-8"))
vercel: dict[str, Any] = json.loads(VERCEL.read_text(encoding="utf-8"))
services = {s["name"]: s for s in blueprint["services"]}
group = {v["key"]: v for v in blueprint["envVarGroups"][0]["envVars"]}
SECRETS = {"SESSION_SECRET", "DATABASE_URL", "MIGRATION_DATABASE_URL", "REDIS_URL"}


def test_the_demo_settings_pass_the_apps_own_validation() -> None:
    values = {k.lower(): v["value"] for k, v in group.items() if "value" in v}
    settings = Settings(
        _env_file=None,
        **values,
        session_secret=SecretStr("g" * 44),  # Render's generateValue: base64 of 256 bits
        frontend_url="https://cairn-demo.vercel.app",
        cors_origins="https://cairn-demo.vercel.app",
        database_url="postgresql://cairn_api:x@db:5432/cairn",
    )
    assert settings.app_env == "demo"
    assert settings.auth_provider == "guest"
    assert settings.cookie_secure and settings.is_public


def test_no_secret_is_written_in_the_blueprint() -> None:
    entries = [*group.values()]
    for service in blueprint["services"]:
        entries += [e for e in service.get("envVars", []) if "key" in e]
    for entry in entries:
        if entry["key"] in SECRETS:
            assert "value" not in entry, f"{entry['key']} must not have a literal value"
    assert group["SESSION_SECRET"] == {"key": "SESSION_SECRET", "generateValue": True}


def test_the_api_runs_as_the_least_privileged_role_and_migrates_as_owner() -> None:
    api = {e.get("key"): e for e in services["cairn-demo-api"]["envVars"]}
    assert api["DATABASE_URL"] == {"key": "DATABASE_URL", "sync": False}
    assert api["MIGRATION_DATABASE_URL"]["fromDatabase"]["name"] == "cairn-demo-db"
    assert services["cairn-demo-api"]["preDeployCommand"] == "alembic upgrade head"
    for name in ("cairn-demo-worker", "cairn-demo-beat"):
        keys = {e.get("key") for e in services[name]["envVars"]}
        assert "MIGRATION_DATABASE_URL" not in keys, name


def test_the_celery_architecture_is_kept() -> None:
    commands = {n: s.get("dockerCommand", "") for n, s in services.items()}
    assert sum(" beat " in c for c in commands.values()) == 1  # exactly one scheduler
    assert sum(" worker " in c for c in commands.values()) == 1
    for name, command in commands.items():
        # Not documented whether Render runs dockerCommand through a shell: no $VAR, no glob.
        assert "$" not in command and "*" not in command, name
    redis = services["cairn-demo-redis"]
    assert redis["type"] == "keyvalue" and redis["maxmemoryPolicy"] == "noeviction"
    assert redis["ipAllowList"] == [] and blueprint["databases"][0]["ipAllowList"] == []


def test_vercel_proxies_the_api_to_the_render_service() -> None:
    host = f"https://{services['cairn-demo-api']['name']}.onrender.com"
    proxied = {r["source"]: r["destination"] for r in vercel["rewrites"][:-1]}
    assert proxied["/api/:path*"] == f"{host}/api/:path*"
    assert proxied["/healthz"] == f"{host}/healthz"
    assert all(d.startswith(host) for d in proxied.values())


@pytest.mark.parametrize(
    ("path", "spa"),
    [
        ("/", False),  # the pre-rendered homepage (index.html)
        ("/app/overview", True),
        ("/app/settings/account", True),
        ("/login", True),
        ("/invite/abc", True),
        ("/api/v1/me", False),
        ("/assets/index-1a2b.js", False),
        ("/healthz", False),
        ("/.well-known/security.txt", False),
        ("/favicon.svg", False),
    ],
)
def test_vercel_serves_the_app_shell_for_client_routes_only(path: str, spa: bool) -> None:
    fallback = vercel["rewrites"][-1]
    assert fallback["destination"] == "/app.html"
    assert bool(re.fullmatch(fallback["source"], path)) is spa


def test_vercel_sends_the_same_security_headers_as_nginx() -> None:
    headers = {h["key"]: h["value"] for h in vercel["headers"][-1]["headers"]}
    nginx = (VERCEL.parent / "nginx.conf").read_text(encoding="utf-8")
    for key in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options"):
        assert f'add_header {key} "{headers[key]}"' in nginx, key
    assert "connect-src 'self'" in headers["Content-Security-Policy"]
    assert "find dist -name '*.map' -delete" in vercel["buildCommand"]
