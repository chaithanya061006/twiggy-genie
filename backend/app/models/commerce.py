"""Cart, CartItem, Order, OrderItem, and OrderConfirmation SQLAlchemy models."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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

from backend.app.core.constants import (
    CONFIRMATION_STATE_PREVIEWED,
    ORDER_STATUS_PLACED,
)
from backend.app.db.base import Base

JSON_LIST = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint(
            "active_budget_inr IS NULL OR active_budget_inr > 0",
            name="positive_active_budget",
        ),
        CheckConstraint(
            "active_diet IS NULL OR active_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="valid_active_diet",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="SET NULL"), nullable=True
    )
    # Request-scoped constraints persisted so later tool calls cannot bypass them
    active_budget_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_diet: Mapped[str | None] = mapped_column(String(16), nullable=True)
    active_allergens: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="cart")
    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "dish_id", name="cart_dish"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    cart_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("carts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    cart: Mapped[Cart] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship("Dish")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("subtotal_inr >= 0", name="non_negative_subtotal"),
        CheckConstraint("delivery_fee_inr >= 0", name="non_negative_delivery_fee"),
        CheckConstraint("gst_inr >= 0", name="non_negative_gst"),
        CheckConstraint("total_inr >= 0", name="non_negative_total"),
        CheckConstraint("eta_minutes > 0", name="positive_eta"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ORDER_STATUS_PLACED, index=True
    )
    subtotal_inr: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    delivery_fee_inr: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    gst_inr: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    total_inr: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_city: Mapped[str] = mapped_column(String(64), nullable=False)
    delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_value_reconfirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Persistent lifecycle timestamps for restart-safe simulation
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    preparing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    out_for_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="orders")
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    confirmations: Mapped[list[OrderConfirmation]] = relationship(
        back_populates="order"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint("unit_price_inr >= 0", name="non_negative_unit_price"),
        CheckConstraint("line_total_inr >= 0", name="non_negative_line_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("dishes.id"), nullable=False, index=True
    )
    dish_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    veg_type_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    jain_friendly_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False)
    allergens_snapshot: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)

    order: Mapped[Order] = relationship(back_populates="items")


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    __table_args__ = (
        CheckConstraint("quoted_total_inr >= 0", name="non_negative_quoted_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cart_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("carts.id", ondelete="SET NULL"), nullable=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="SET NULL"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    cart_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    subtotal_inr: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    delivery_fee_inr: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    gst_inr: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    quoted_total_inr: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)

    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_city: Mapped[str] = mapped_column(String(64), nullable=False, default="Bengaluru")
    delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True)

    effective_diet: Mapped[str | None] = mapped_column(String(16), nullable=True)
    effective_allergens: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)
    effective_budget_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)

    confirmation_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CONFIRMATION_STATE_PREVIEWED, index=True
    )
    requires_high_value_reconfirm: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    high_value_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    high_value_approval_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    high_value_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    is_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    invalidation_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[User] = relationship("User", back_populates="order_confirmations")
    order: Mapped[Order | None] = relationship(back_populates="confirmations")
