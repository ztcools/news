"""add images, remove one_liner fields

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-15
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # raw_items: add images column
    op.execute("ALTER TABLE raw_items ADD COLUMN IF NOT EXISTS images JSONB NOT NULL DEFAULT '[]'::jsonb")
    # events: add images column
    op.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS images JSONB NOT NULL DEFAULT '[]'::jsonb")
    # events: drop one_liner/one_liner_cn/summary (need to drop dependent search_vector first)
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS search_vector CASCADE")
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS one_liner CASCADE")
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS one_liner_cn CASCADE")
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS summary CASCADE")
    # recreate search_vector with new expression
    op.execute(
        "ALTER TABLE events ADD COLUMN search_vector TSVECTOR "
        "GENERATED ALWAYS AS (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(content,''))) STORED"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_search_vector ON events USING gin (search_vector)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_events_search_vector")
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS search_vector CASCADE")
    op.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS one_liner TEXT")
    op.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS one_liner_cn TEXT")
    op.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS summary TEXT")
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS images CASCADE")
    op.execute("ALTER TABLE raw_items DROP COLUMN IF EXISTS images CASCADE")
    op.execute(
        "ALTER TABLE events ADD COLUMN search_vector TSVECTOR "
        "GENERATED ALWAYS AS (to_tsvector('english', coalesce(title,'') || ' ' || "
        "coalesce(one_liner,'') || ' ' || coalesce(summary,''))) STORED"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_search_vector ON events USING gin (search_vector)")
