"""add videos column

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-16
"""
from typing import Sequence, Union
from alembic import op

revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS videos JSONB NOT NULL DEFAULT '[]'::jsonb")
    op.execute("ALTER TABLE raw_items ADD COLUMN IF NOT EXISTS videos JSONB NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE events DROP COLUMN IF EXISTS videos")
    op.execute("ALTER TABLE raw_items DROP COLUMN IF EXISTS videos")
