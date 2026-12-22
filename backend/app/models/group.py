"""Phase 9 SQLAlchemy models for Group Ordering sessions, participants, items, and confirmations."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

JSON_LIST = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GroupSession(Base):
    __tablename__ = "group_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('OPEN', 'CLOSED', 'ORDERED')", name="valid_group_status"),
        CheckConstraint("version >= 1", name="positive_group_version"),
        CheckConstraint(
            "active_budget_inr IS NULL OR active_budget_inr > 0",
            name="positive_group_budget",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    host_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="SET NULL"), nullable=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", index=True)
    invite_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    invite_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    invite_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active_budget_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    participants: Mapped[list[GroupParticipant]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    items: Mapped[list[GroupCartItem]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    confirmations: Mapped[list[GroupConfirmation]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class GroupParticipant(Base):
    __tablename__ = "group_participants"
    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="group_user"),
        CheckConstraint("role IN ('HOST', 'MEMBER')", name="valid_group_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("group_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="MEMBER")
    diet_snapshot: Mapped[str] = mapped_column(String(16), nullable=False, default="nonveg")
    allergens_snapshot: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    group: Mapped[GroupSession] = relationship(back_populates="participants")
    items: Mapped[list[GroupCartItem]] = relationship(
        back_populates="participant", cascade="all, delete-orphan"
    )


class GroupCartItem(Base):
    __tablename__ = "group_cart_items"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 50", name="valid_group_item_qty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("group_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("group_participants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # List of participant UUID strings; when is_shared=True and empty, applies to ALL group members.
    shared_consumer_ids: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    group: Mapped[GroupSession] = relationship(back_populates="items")
    participant: Mapped[GroupParticipant] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship("Dish")


class GroupConfirmation(Base):
    __tablename__ = "group_confirmations"
    __table_args__ = (
        CheckConstraint("quoted_total_inr >= 0", name="non_negative_group_quoted_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("group_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    host_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    group_version: Mapped[int] = mapped_column(Integer, nullable=False)
    quoted_total_inr: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_city: Mapped[str] = mapped_column(String(64), nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    requires_high_value_reconfirm: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    high_value_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    high_value_approval_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    invalidation_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    group: Mapped[GroupSession] = relationship(back_populates="confirmations")
