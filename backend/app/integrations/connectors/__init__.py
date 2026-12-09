"""Connector registry. Tests swap in mock HTTP transports through `TRANSPORTS`."""

from collections.abc import Callable
from datetime import date
from typing import Any

from app.integrations.connectors import anthropic as anthropic_connector
from app.integrations.connectors import openai as openai_connector
from app.integrations.connectors.base import Connector, FactRow

PROVIDER_NAMES = {"openai": "OpenAI", "anthropic": "Anthropic"}

# provider -> mock transport (tests only; None in production)
TRANSPORTS: dict[str, Any] = {}

NORMALIZERS: dict[str, Callable[[str, date, dict[str, Any]], FactRow]] = {
    "openai": openai_connector.normalize,
    "anthropic": anthropic_connector.normalize,
}


def get_connector(provider: str, secret: str) -> Connector:
    if provider == "openai":
        return openai_connector.OpenAIConnector(secret, transport=TRANSPORTS.get("openai"))
    if provider == "anthropic":
        return anthropic_connector.AnthropicConnector(secret, transport=TRANSPORTS.get("anthropic"))
    raise ValueError(f"Unknown provider: {provider}")
