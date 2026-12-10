"""Data retention: purge raw provider records, demo requests and old sessions

The API role cannot read across organizations or delete demo requests. The nightly purge goes
through cairn_purge_expired(), a SECURITY DEFINER function like cairn_due_integrations(): it
deletes only raw usage records older than their organization's retention_days, demo requests
older than the given number of days, and sign-in sessions (with their IP address and user
agent) that expired or were revoked more than 30 days ago, and returns the counts. The
owner-only policies below let it do that under forced row-level security; no other role
matches them.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    owner = op.get_bind().execute(sa.text("SELECT current_user")).scalar_one()
    op.execute(f"""
        CREATE POLICY retention_read ON organizations FOR SELECT
        USING (current_user = '{owner}')
    """)
    op.execute(f"""
        CREATE POLICY retention_read ON raw_usage_records FOR SELECT
        USING (current_user = '{owner}')
    """)
    op.execute(f"""
        CREATE POLICY retention_purge ON raw_usage_records FOR DELETE
        USING (current_user = '{owner}')
    """)
    op.execute("""
        CREATE FUNCTION cairn_purge_expired(demo_request_days integer)
        RETURNS TABLE (raw_records bigint, demo_requests bigint, sessions bigint)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public AS $$
        DECLARE
            raw_count bigint;
            demo_count bigint;
            session_count bigint;
        BEGIN
            IF demo_request_days IS NULL OR demo_request_days < 1 THEN
                RAISE EXCEPTION 'demo_request_days must be at least 1';
            END IF;
            DELETE FROM raw_usage_records r
            USING organizations o
            WHERE o.id = r.org_id
              AND o.retention_days > 0
              AND r.day < current_date - o.retention_days;
            GET DIAGNOSTICS raw_count = ROW_COUNT;
            DELETE FROM demo_requests
            WHERE created_at < now() - make_interval(days => demo_request_days);
            GET DIAGNOSTICS demo_count = ROW_COUNT;
            DELETE FROM sessions
            WHERE expires_at < now() - interval '30 days'
               OR revoked_at < now() - interval '30 days';
            GET DIAGNOSTICS session_count = ROW_COUNT;
            RETURN QUERY SELECT raw_count, demo_count, session_count;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION cairn_purge_expired(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION cairn_purge_expired(integer) TO cairn_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION cairn_purge_expired(integer)")
    op.execute("DROP POLICY retention_purge ON raw_usage_records")
    op.execute("DROP POLICY retention_read ON raw_usage_records")
    op.execute("DROP POLICY retention_read ON organizations")
