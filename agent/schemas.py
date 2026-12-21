"""Typed Pydantic v2 schemas for Twiggy Genie chat, tool traces, consent, and conversations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


class ToolTraceEntry(BaseModel):
    tool_name: str
    label: str
    status: str  # "ok" | "blocked" | "error" | "awaiting_consent"
    summary: str
    error_code: str | None = None


class PendingConsentSummary(BaseModel):
    action_type: str  # normal_order_confirm | high_value_initial_confirm | high_value_final_approval | cart_replace_confirm | cancel_order_confirm
    stage: str
    expires_at: datetime | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    quoted_total_inr: str | None = None
    delivery_address: str | None = None
    eta_minutes: int | None = None
    order_id: str | None = None
    items_summary: list[dict[str, Any]] = Field(default_factory=list)
    prompt_to_user: str


class UsageMetadataResponse(BaseModel):
    model: str
    prompt_tokens: int = 0
    candidate_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0


class ChatCards(BaseModel):
    restaurants: list[dict[str, Any]] = Field(default_factory=list)
    dishes: list[dict[str, Any]] = Field(default_factory=list)
    cart: dict[str, Any] | None = None
    order: dict[str, Any] | None = None
    preview: dict[str, Any] | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    turn_number: int
    reply: str
    tool_trace: list[ToolTraceEntry] = Field(default_factory=list)
    pending_confirmation: PendingConsentSummary | None = None
    cards: ChatCards = Field(default_factory=ChatCards)
    usage: UsageMetadataResponse | None = None
    error_code: str | None = None


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    turn_count: int
    preferences: dict[str, Any] = Field(default_factory=dict)
    has_pending_confirmation: bool = False
    usage: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ConversationMessageResponse(BaseModel):
    id: uuid.UUID
    turn_number: int
    role: str
    content: str
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    cards: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, Any] | None = None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    id: uuid.UUID
    title: str
    turn_count: int
    preferences: dict[str, Any] = Field(default_factory=dict)
    pending_confirmation: PendingConsentSummary | None = None
    usage: dict[str, Any] = Field(default_factory=dict)
    messages: list[ConversationMessageResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
