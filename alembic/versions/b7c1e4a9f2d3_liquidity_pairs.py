"""liquidity pairs field

Revision ID: b7c1e4a9f2d3
Revises: f6a1b2c3d4e5
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7c1e4a9f2d3"
down_revision: str | None = "f6a1b2c3d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("liquidity_pairs", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "posts",
        sa.Column(
            "liquidity_pairs_meta",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("posts", "liquidity_pairs_meta")
    op.drop_column("posts", "liquidity_pairs")
