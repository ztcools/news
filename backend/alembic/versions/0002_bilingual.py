"""bilingual: add Chinese translation columns to events

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-14

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("events", sa.Column("title_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("one_liner_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("summary_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("why_matters_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("impact_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("audience_cn", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("future_trend_cn", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "future_trend_cn")
    op.drop_column("events", "audience_cn")
    op.drop_column("events", "impact_cn")
    op.drop_column("events", "why_matters_cn")
    op.drop_column("events", "summary_cn")
    op.drop_column("events", "one_liner_cn")
    op.drop_column("events", "title_cn")
