"""Connector registry. Tests swap in mock HTTP transports through `TRANSPORTS`."""

from collections.abc import Callable
from datetime import date
from typing import Any

from app.integrations.connectors import anthropic as anthropic_connector
from app.integrations.connectors import github_copilot as copilot_connector
from app.integrations.connectors import openai as openai_connector
from app.integrations.connectors.base import Connector, FactRow

PROVIDER_NAMES = {"openai": "OpenAI", "anthropic": "Anthropic", "github_copilot": "GitHub Copilot"}
# Providers billed per seat: they report seats and activity, not money.
SEAT_PROVIDERS = frozenset({"github_copilot"})

# provider -> mock transport (tests only; None in production)
TRANSPORTS: dict[str, Any] = {}

NORMALIZERS: dict[str, Callable[[str, date, dict[str, Any]], FactRow]] = {
    "openai": openai_connector.normalize,
    "anthropic": anthropic_connector.normalize,
}
ACTIVITY_NORMALIZERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "github_copilot": copilot_connector.normalize_user_day,
}


def get_connector(provider: str, secret: str, account: str | None = None) -> Connector:
    if provider == "openai":
        return openai_connector.OpenAIConnector(secret, transport=TRANSPORTS.get("openai"))
    if provider == "anthropic":
        return anthropic_connector.AnthropicConnector(secret, transport=TRANSPORTS.get("anthropic"))
    if provider == "github_copilot":
        return copilot_connector.GitHubCopilotConnector(
            secret, account=account or "", transport=TRANSPORTS.get("github_copilot")
        )
    raise ValueError(f"Unknown provider: {provider}")
