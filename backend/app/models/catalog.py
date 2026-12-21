"""Restaurant and Dish SQLAlchemy models preserving official dataset IDs and fields."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

JSON_LIST = JSON().with_variant(JSONB(), "postgresql")


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("price_band BETWEEN 1 AND 4", name="valid_price_band"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="valid_rating"),
        Index("ix_restaurants_city_cuisine_open", "city", "cuisine", "is_open"),
    )

    # Original dataset ID (e.g., "R001" .. "R120")
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Untrusted external data: stored verbatim, never treated as instructions
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True, default=True)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False)

    dishes: Mapped[list[Dish]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan"
    )


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')", name="valid_veg_type"
        ),
        # NOTE: Actual dataset contains spice_level values 0..5 (430 dishes have 0).
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="valid_spice_level"),
        CheckConstraint("price >= 0", name="non_negative_price"),
        CheckConstraint("prep_minutes > 0", name="positive_prep_minutes"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="valid_rating"),
        Index("ix_dishes_restaurant_veg_jain", "restaurant_id", "veg_type", "jain_friendly"),
        Index("ix_dishes_price_spice", "price", "spice_level"),
        # NOTE: Deliberately NO unique constraint on (restaurant_id, name):
        # dataset contains 739 duplicate (restaurant_id, name) pairs with distinct IDs.
    )

    # Original dataset ID (e.g., "D0001" .. "D3000")
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True, default=False)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    allergens: Mapped[list[str]] = mapped_column(JSON_LIST, nullable=False, default=list)
    price: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
