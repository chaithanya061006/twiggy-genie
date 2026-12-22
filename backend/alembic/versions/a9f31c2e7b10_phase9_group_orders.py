"""phase9_group_orders — backward-compatible additive tables for group ordering.

Revision ID: a9f31c2e7b10
Revises: 64ee8ceed285
Create Date: 2026-12-22 18:35:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a9f31c2e7b10"
down_revision = "64ee8ceed285"
branch_labels = None
depends_on = None

JSON_LIST = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "group_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("host_user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="OPEN"),
        sa.Column("invite_token_hash", sa.String(length=64), nullable=False),
        sa.Column("invite_revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("invite_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active_budget_inr", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED', 'ORDERED')", name=op.f("ck_group_sessions_valid_group_status")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_group_sessions_positive_group_version")),
        sa.CheckConstraint("active_budget_inr IS NULL OR active_budget_inr > 0", name=op.f("ck_group_sessions_positive_group_budget")),
        sa.ForeignKeyConstraint(["host_user_id"], ["users.id"], name=op.f("fk_group_sessions_host_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_group_sessions_order_id_orders"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], name=op.f("fk_group_sessions_restaurant_id_restaurants"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_sessions")),
        sa.UniqueConstraint("invite_token_hash", name=op.f("uq_group_sessions_invite_token_hash")),
    )
    op.create_index(op.f("ix_group_sessions_host_user_id"), "group_sessions", ["host_user_id"], unique=False)
    op.create_index(op.f("ix_group_sessions_invite_token_hash"), "group_sessions", ["invite_token_hash"], unique=True)
    op.create_index(op.f("ix_group_sessions_status"), "group_sessions", ["status"], unique=False)

    op.create_table(
        "group_participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False, server_default="MEMBER"),
        sa.Column("diet_snapshot", sa.String(length=16), nullable=False, server_default="nonveg"),
        sa.Column("allergens_snapshot", JSON_LIST, nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('HOST', 'MEMBER')", name=op.f("ck_group_participants_valid_group_role")),
        sa.ForeignKeyConstraint(["group_id"], ["group_sessions.id"], name=op.f("fk_group_participants_group_id_group_sessions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_group_participants_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_participants")),
        sa.UniqueConstraint("group_id", "user_id", name="uq_group_participants_group_user"),
    )
    op.create_index(op.f("ix_group_participants_group_id"), "group_participants", ["group_id"], unique=False)
    op.create_index(op.f("ix_group_participants_user_id"), "group_participants", ["user_id"], unique=False)

    op.create_table(
        "group_cart_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("shared_consumer_ids", JSON_LIST, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0 AND quantity <= 50", name=op.f("ck_group_cart_items_valid_group_item_qty")),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], name=op.f("fk_group_cart_items_dish_id_dishes"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["group_sessions.id"], name=op.f("fk_group_cart_items_group_id_group_sessions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["participant_id"], ["group_participants.id"], name=op.f("fk_group_cart_items_participant_id_group_participants"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_cart_items")),
    )
    op.create_index(op.f("ix_group_cart_items_dish_id"), "group_cart_items", ["dish_id"], unique=False)
    op.create_index(op.f("ix_group_cart_items_group_id"), "group_cart_items", ["group_id"], unique=False)
    op.create_index(op.f("ix_group_cart_items_participant_id"), "group_cart_items", ["participant_id"], unique=False)

    op.create_table(
        "group_confirmations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("host_user_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("group_version", sa.Integer(), nullable=False),
        sa.Column("quoted_total_inr", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("delivery_address", sa.Text(), nullable=False),
        sa.Column("delivery_city", sa.String(length=64), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column("requires_high_value_reconfirm", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("high_value_confirmed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("high_value_approval_hash", sa.String(length=64), nullable=True),
        sa.Column("is_used", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("invalidation_reason", sa.String(length=120), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quoted_total_inr >= 0", name=op.f("ck_group_confirmations_non_negative_group_quoted_total")),
        sa.ForeignKeyConstraint(["group_id"], ["group_sessions.id"], name=op.f("fk_group_confirmations_group_id_group_sessions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["host_user_id"], ["users.id"], name=op.f("fk_group_confirmations_host_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_group_confirmations_order_id_orders"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_confirmations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_group_confirmations_token_hash")),
    )
    op.create_index(op.f("ix_group_confirmations_group_id"), "group_confirmations", ["group_id"], unique=False)
    op.create_index(op.f("ix_group_confirmations_host_user_id"), "group_confirmations", ["host_user_id"], unique=False)
    op.create_index(op.f("ix_group_confirmations_token_hash"), "group_confirmations", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_table("group_confirmations")
    op.drop_table("group_cart_items")
    op.drop_table("group_participants")
    op.drop_table("group_sessions")
