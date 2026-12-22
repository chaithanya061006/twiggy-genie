"""Add G2 past-order preference memory controls to user_profiles.

Revision ID: b4e2d9c1f033
Revises: a9f31c2e7b10
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4e2d9c1f033"
down_revision = "a9f31c2e7b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column(
            "preference_memory_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "preference_memory_cleared_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "preference_memory_cleared_at")
    op.drop_column("user_profiles", "preference_memory_enabled")
