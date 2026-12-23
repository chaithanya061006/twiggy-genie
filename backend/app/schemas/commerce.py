"""Strongly typed Pydantic v2 schemas for Phase 3 Commerce API & MCP readiness."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.constants import (
    normalize_allergens,
    normalize_city,
    normalize_diet,
)


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


# --- Cart Requests ---

class CartAddItemRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = Field(
        default=False,
        description="Explicit approval required to clear an existing cart from another restaurant.",
    )
    # Optional request-scoped constraints persisted on cart (can only tighten, never weaken)
    max_budget_inr: int | None = Field(default=None, gt=0, le=100000)
    extra_diet: str | None = None
    extra_allergens: list[str] = Field(default_factory=list)

    @field_validator("dish_id")
    @classmethod
    def _normalize_dish_id(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("extra_diet")
    @classmethod
    def _validate_extra_diet(cls, value: str | None) -> str | None:
        return normalize_diet(value) if value is not None else None

    @field_validator("extra_allergens")
    @classmethod
    def _validate_extra_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)


class CartUpdateItemRequest(BaseModel):
    quantity: int = Field(..., ge=1, le=50)
    max_budget_inr: int | None = Field(default=None, gt=0, le=100000)


class CartReplaceItemRequest(BaseModel):
    new_dish_id: str = Field(..., min_length=1, max_length=16)
    quantity: int | None = Field(default=None, ge=1, le=50)
    max_budget_inr: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("new_dish_id")
    @classmethod
    def _normalize_dish_id(cls, value: str) -> str:
        return value.strip().upper()


class CartBudgetUpdateRequest(BaseModel):
    """Explicit user action to set/raise/clear the cart-scoped hard budget (never overrides profile)."""

    max_budget_inr: int | None = Field(default=None, gt=0, le=100000)


# --- Cart Responses ---

class CartItemResponse(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    quantity: int
    unit_price_inr: Decimal
    line_total_inr: Decimal
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int


class CartPricingResponse(BaseModel):
    subtotal_inr: Decimal
    delivery_fee_inr: Decimal
    gst_inr: Decimal
    total_inr: Decimal
    currency: str = "INR"
    pricing_note: str = (
        "Uses exact original dataset dish prices; unspecified extra charges default to ₹0.00."
    )


class CartResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str | None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    version: int
    item_count: int
    total_quantity: int
    items: list[CartItemResponse]
    pricing: CartPricingResponse
    effective_diet: str | None = None
    effective_allergens: list[str] = Field(default_factory=list)
    effective_budget_inr: int | None = None
    eta_minutes: int | None = None
    eta_distance_km: float | None = None
    eta_distance_source: str | None = None
    updated_at: datetime


# --- Order Preview & Confirmation Requests/Responses ---

class OrderPreviewRequest(BaseModel):
    delivery_address: str | None = Field(default=None, min_length=3, max_length=500)
    delivery_city: str | None = None
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)
    max_budget_inr: int | None = Field(default=None, gt=0, le=100000)
    extra_diet: str | None = None
    extra_allergens: list[str] = Field(default_factory=list)

    @field_validator("delivery_city")
    @classmethod
    def _validate_city(cls, value: str | None) -> str | None:
        return normalize_city(value) if value is not None else None

    @field_validator("extra_diet")
    @classmethod
    def _validate_diet(cls, value: str | None) -> str | None:
        return normalize_diet(value) if value is not None else None

    @field_validator("extra_allergens")
    @classmethod
    def _validate_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)


class HighValueApprovalRequest(BaseModel):
    expected_total_inr: Decimal = Field(..., gt=0)


class HighValueApprovalResponse(BaseModel):
    confirmation_id: str
    confirmation_state: str
    high_value_approval_id: str
    quoted_total_inr: Decimal
    approved_at: datetime
    expires_at: datetime
    message: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=16, max_length=128)
    high_value_approval_id: str | None = Field(default=None, max_length=128)


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    confirmation_state: str
    expires_at: datetime
    expires_in_seconds: int
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    pricing: CartPricingResponse
    eta_minutes: int
    eta_distance_km: float
    eta_distance_source: str
    delivery_address: str
    delivery_city: str
    effective_diet: str | None
    effective_allergens: list[str]
    effective_budget_inr: int | None
    requires_high_value_reconfirm: bool
    high_value_threshold_inr: int
    next_step: str


# --- Order Responses & Cancellation ---

class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dish_id: str
    dish_name: str
    quantity: int
    unit_price_inr: Decimal
    line_total_inr: Decimal
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


class OrderTimelineResponse(BaseModel):
    placed_at: datetime
    accepted_at: datetime | None = None
    preparing_at: datetime | None = None
    out_for_delivery_at: datetime | None = None
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None


class OrderResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str | None = None
    status: str
    subtotal_inr: Decimal
    delivery_fee_inr: Decimal
    gst_inr: Decimal
    total_inr: Decimal
    eta_minutes: int
    delivery_address: str
    delivery_city: str
    high_value_reconfirmed: bool
    can_cancel: bool
    cancellation_reason: str | None = None
    timeline: OrderTimelineResponse
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    total: int
    items: list[OrderResponse]


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)
