"""More integrations: Cursor, Azure OpenAI, AWS Bedrock, Google Vertex, Google Workspace

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "provider IN ('openai','anthropic','github_copilot')"
NEW = (
    "provider IN ('openai','anthropic','github_copilot','cursor','azure_openai',"
    "'aws_bedrock','google_vertex','google_workspace')"
)


def upgrade() -> None:
    op.add_column(
        "integrations",
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.drop_constraint(op.f("ck_integrations_provider_valid"), "integrations", type_="check")
    op.create_check_constraint(op.f("ck_integrations_provider_valid"), "integrations", NEW)


def downgrade() -> None:
    op.execute(
        "DELETE FROM integrations WHERE provider IN "
        "('cursor','azure_openai','aws_bedrock','google_vertex','google_workspace')"
    )
    op.drop_constraint(op.f("ck_integrations_provider_valid"), "integrations", type_="check")
    op.create_check_constraint(op.f("ck_integrations_provider_valid"), "integrations", OLD)
    op.drop_column("integrations", "config")
