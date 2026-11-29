"""liquidity pairs publication status

Revision ID: c9d2e5f7a1b3
Revises: b7c1e4a9f2d3
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c9d2e5f7a1b3"
down_revision: str | None = "b7c1e4a9f2d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = (
    "'draft','pending_review','approved','rejected','publishing',"
    "'published','failed','archived'"
)
NEW_STATUSES = (
    "'draft','pending_review','approved','rejected','publishing',"
    "'published','pairs_published','all_published','failed','archived'"
)


def upgrade() -> None:
    op.drop_constraint("ck_posts_status", "posts", type_="check")
    op.add_column(
        "posts",
        sa.Column("liquidity_pairs_published_at", sa.DateTime(timezone=True)),
    )
    op.create_check_constraint("ck_posts_status", "posts", f"status IN ({NEW_STATUSES})")


def downgrade() -> None:
    op.drop_constraint("ck_posts_status", "posts", type_="check")
    op.execute("UPDATE posts SET status = 'approved' WHERE status = 'pairs_published'")
    op.execute("UPDATE posts SET status = 'published' WHERE status = 'all_published'")
    op.create_check_constraint("ck_posts_status", "posts", f"status IN ({OLD_STATUSES})")
    op.drop_column("posts", "liquidity_pairs_published_at")
