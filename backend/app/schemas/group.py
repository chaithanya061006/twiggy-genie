"""Pydantic v2 schemas for Phase 9 Group Ordering (zero private member PII leaked)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class GroupCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    active_budget_inr: int | None = Field(default=None, gt=0, le=100000)
    invite_expires_hours: int = Field(default=24, ge=1, le=168)


class GroupJoinRequest(BaseModel):
    invite_token: str = Field(..., min_length=16, max_length=128)


class GroupAddItemRequest(BaseModel):
    dish_id: str = Field(..., pattern=r"^[Dd]\d{4}$")
    quantity: int = Field(default=1, ge=1, le=50)
    is_shared: bool = False
    shared_consumer_ids: list[uuid.UUID] = Field(default_factory=list)
    replace_group_cart: bool = False


class GroupUpdateItemRequest(BaseModel):
    quantity: int = Field(..., ge=1, le=50)


class GroupPreviewRequest(BaseModel):
    delivery_address: str | None = Field(default=None, min_length=3, max_length=300)
    delivery_city: str | None = None


class GroupHighValueApprovalRequest(BaseModel):
    expected_total_inr: Decimal = Field(..., ge=0)


class GroupPlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=16, max_length=128)
    high_value_approval_id: str | None = Field(default=None, min_length=16, max_length=128)


class GroupParticipantResponse(BaseModel):
    """Non-sensitive participant view (NO email, password, JWT, or home address)."""

    id: uuid.UUID
    display_name: str
    role: str
    diet: str
    allergens: list[str]
    subtotal_inr: Decimal
    is_me: bool = False
    joined_at: datetime


class GroupCartItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    quantity: int
    unit_price_inr: Decimal
    line_total_inr: Decimal
    participant_id: uuid.UUID
    participant_name: str
    is_shared: bool
    shared_consumer_ids: list[str]
    can_edit: bool = False


class GroupResponse(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    version: int
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    order_id: uuid.UUID | None = None
    active_budget_inr: int | None = None
    invite_revoked: bool
    invite_expires_at: datetime
    my_role: str
    is_host: bool
    participants: list[GroupParticipantResponse]
    items: list[GroupCartItemResponse]
    total_quantity: int
    total_inr: Decimal
    cross_contact_disclaimer: str
    created_at: datetime
    updated_at: datetime


class GroupCreateResponse(BaseModel):
    group: GroupResponse
    invite_token: str


class GroupInviteResponse(BaseModel):
    group_id: uuid.UUID
    invite_token: str
    invite_expires_at: datetime


class GroupPreviewResponse(BaseModel):
    group_id: uuid.UUID
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    total_inr: Decimal
    subtotal_inr: Decimal
    delivery_fee_inr: Decimal
    gst_inr: Decimal
    eta_minutes: int
    delivery_address: str
    delivery_city: str
    requires_high_value_reconfirm: bool
    group_version: int
    cross_contact_disclaimer: str


class GroupHighValueApprovalResponse(BaseModel):
    group_id: uuid.UUID
    high_value_approval_id: str
    approved_total_inr: Decimal
    expires_at: datetime
