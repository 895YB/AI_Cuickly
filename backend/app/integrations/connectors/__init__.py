"""Connector registry. Tests swap in mock HTTP transports through `TRANSPORTS`."""

from collections.abc import Callable
from datetime import date
from typing import Any

from app.integrations.connectors import anthropic as anthropic_connector
from app.integrations.connectors import aws_bedrock as aws_connector
from app.integrations.connectors import azure_openai as azure_connector
from app.integrations.connectors import cursor as cursor_connector
from app.integrations.connectors import github_copilot as copilot_connector
from app.integrations.connectors import google as google_connector
from app.integrations.connectors import openai as openai_connector
from app.integrations.connectors.base import Connector, FactRow

PROVIDER_NAMES = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "github_copilot": "GitHub Copilot",
    "cursor": "Cursor",
    "azure_openai": "Azure OpenAI",
    "aws_bedrock": "AWS Bedrock",
    "google_vertex": "Google Vertex AI",
    "google_workspace": "Google Workspace",
}
# "available": validated on a real account (docs/integrations/validation.md): a month of
# non-zero spend reconciles within 0.5%, or seats / directory match the provider's console.
# "beta": everything else; the UI says so until that check passes.
PROVIDER_STATUS = {
    # Connected to real accounts in Phase 5, but those had $0 spend, so the 0.5% check is open.
    "openai": "beta",
    "anthropic": "beta",
    "github_copilot": "beta",  # the live check against a real organization is still pending
    "cursor": "beta",
    "azure_openai": "beta",
    "aws_bedrock": "beta",
    "google_vertex": "beta",
    "google_workspace": "beta",
}
# Providers with paid seats and per-user activity (Cursor also reports on-demand charges).
SEAT_PROVIDERS = frozenset({"github_copilot", "cursor"})
# Providers that only read the people directory: no spend, no seats.
DIRECTORY_PROVIDERS = frozenset({"google_workspace"})

# provider -> mock transport (tests only; None in production)
TRANSPORTS: dict[str, Any] = {}

NORMALIZERS: dict[str, Callable[[str, date, dict[str, Any]], FactRow]] = {
    "openai": openai_connector.normalize,
    "anthropic": anthropic_connector.normalize,
    "cursor": cursor_connector.normalize,
    "azure_openai": azure_connector.normalize,
    "aws_bedrock": aws_connector.normalize,
    "google_vertex": google_connector.normalize_vertex,
}
ACTIVITY_NORMALIZERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "github_copilot": copilot_connector.normalize_user_day,
    "cursor": cursor_connector.normalize_user_day,
}


def get_connector(
    provider: str,
    secret: str,
    account: str | None = None,
    config: dict[str, str] | None = None,
    org_id: str = "",
) -> Connector:
    config = config or {}
    transport = TRANSPORTS.get(provider)
    if provider == "openai":
        return openai_connector.OpenAIConnector(secret, transport=transport)
    if provider == "anthropic":
        return anthropic_connector.AnthropicConnector(secret, transport=transport)
    if provider == "github_copilot":
        return copilot_connector.GitHubCopilotConnector(
            secret, account=account or "", transport=transport
        )
    if provider == "cursor":
        return cursor_connector.CursorConnector(secret, transport=transport)
    if provider == "azure_openai":
        return azure_connector.AzureOpenAIConnector(secret, config=config, transport=transport)
    if provider == "aws_bedrock":
        return aws_connector.AwsBedrockConnector(secret, org_id=org_id, transport=transport)
    if provider == "google_vertex":
        return google_connector.GoogleVertexConnector(secret, config=config, transport=transport)
    if provider == "google_workspace":
        return google_connector.GoogleWorkspaceConnector(secret, config=config, transport=transport)
    raise ValueError(f"Unknown provider: {provider}")
