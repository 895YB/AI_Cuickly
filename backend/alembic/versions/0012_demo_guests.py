"""Public demo guests: users.is_guest and the hourly guest purge

A public-demo guest (AUTH_PROVIDER=guest) is a temporary account that owns one demo
workspace. cairn_purge_guests() deletes guest accounts older than the given number of hours,
together with every demo organization whose members are all such guests (its rows cascade).
It is SECURITY DEFINER like cairn_purge_expired(): the API role still cannot read or delete
across organizations. The owner-only policies below let it do that under forced row-level
security; no other role matches them. Organizations with any other member are never touched.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_guest", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    owner = op.get_bind().execute(sa.text("SELECT current_user")).scalar_one()
    op.execute(f"""
        CREATE POLICY guest_purge_read ON memberships FOR SELECT
        USING (current_user = '{owner}')
    """)
    op.execute(f"""
        CREATE POLICY guest_purge ON organizations FOR DELETE
        USING (current_user = '{owner}')
    """)
    op.execute("""
        CREATE FUNCTION cairn_purge_guests(max_age_hours integer)
        RETURNS TABLE (organizations bigint, users bigint)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public AS $$
        DECLARE
            cutoff timestamptz;
            org_count bigint;
            user_count bigint;
        BEGIN
            IF max_age_hours IS NULL OR max_age_hours < 1 THEN
                RAISE EXCEPTION 'max_age_hours must be at least 1';
            END IF;
            cutoff := now() - make_interval(hours => max_age_hours);
            -- Demo workspaces whose members are all expired guests (and that have one).
            DELETE FROM organizations o
            WHERE o.is_demo
              AND EXISTS (SELECT 1 FROM memberships m WHERE m.org_id = o.id)
              AND NOT EXISTS (
                  SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
                  WHERE m.org_id = o.id AND NOT (u.is_guest AND u.created_at < cutoff)
              );
            GET DIAGNOSTICS org_count = ROW_COUNT;
            -- Their accounts; sessions and any remaining memberships cascade.
            DELETE FROM users WHERE is_guest AND created_at < cutoff;
            GET DIAGNOSTICS user_count = ROW_COUNT;
            RETURN QUERY SELECT org_count, user_count;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION cairn_purge_guests(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION cairn_purge_guests(integer) TO cairn_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS cairn_purge_guests(integer)")
    op.execute("DROP POLICY IF EXISTS guest_purge ON organizations")
    op.execute("DROP POLICY IF EXISTS guest_purge_read ON memberships")
    op.drop_column("users", "is_guest")
