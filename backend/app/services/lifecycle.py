"""Restart-safe order lifecycle simulator.

Required sequential states:
    PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
Plus:
    CANCELLED (permitted only from PLACED or ACCEPTED).

Transitions are derived deterministically from persistent `placed_at` +
configurable thresholds in settings so server restarts recover exact state
and timestamps without relying on fragile in-memory timers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import status
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.constants import (
    ALLOWED_ORDER_TRANSITIONS,
    CANCELLABLE_ORDER_STATUSES,
    ORDER_STATUS_ACCEPTED,
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_DELIVERED,
    ORDER_STATUS_OUT_FOR_DELIVERY,
    ORDER_STATUS_PLACED,
    ORDER_STATUS_PREPARING,
)
from backend.app.guardrails.safety import GuardrailError
from backend.app.models.commerce import Order


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _status_thresholds() -> tuple[tuple[int, str, str], ...]:
    s = get_settings()
    return (
        (s.order_accept_after_seconds, ORDER_STATUS_ACCEPTED, "accepted_at"),
        (s.order_prepare_after_seconds, ORDER_STATUS_PREPARING, "preparing_at"),
        (s.order_out_for_delivery_after_seconds, ORDER_STATUS_OUT_FOR_DELIVERY, "out_for_delivery_at"),
        (s.order_deliver_after_seconds, ORDER_STATUS_DELIVERED, "delivered_at"),
    )


def transition_order_status(
    db: Session,
    order: Order,
    target_status: str,
    *,
    reason: str | None = None,
    at_time: datetime | None = None,
    commit: bool = True,
) -> Order:
    """Validate and apply a single forward order status transition."""
    current = order.status
    allowed = ALLOWED_ORDER_TRANSITIONS.get(current, frozenset())
    if target_status not in allowed:
        raise GuardrailError(
            "INVALID_ORDER_TRANSITION",
            f"Cannot transition order '{order.id}' from '{current}' to '{target_status}'.",
            http_status=status.HTTP_409_CONFLICT,
            details={"current_status": current, "target_status": target_status},
        )

    ts = _ensure_aware(at_time) if at_time is not None else _utcnow()
    order.status = target_status
    timestamp_field = {
        ORDER_STATUS_ACCEPTED: "accepted_at",
        ORDER_STATUS_PREPARING: "preparing_at",
        ORDER_STATUS_OUT_FOR_DELIVERY: "out_for_delivery_at",
        ORDER_STATUS_DELIVERED: "delivered_at",
        ORDER_STATUS_CANCELLED: "cancelled_at",
    }.get(target_status)
    if timestamp_field and getattr(order, timestamp_field) is None:
        setattr(order, timestamp_field, ts)
    if target_status == ORDER_STATUS_CANCELLED:
        order.cancellation_reason = reason or "Cancelled by user."

    db.add(order)
    if commit:
        db.commit()
        db.refresh(order)
    return order


def sync_order_lifecycle(
    db: Session,
    order: Order,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> Order:
    """Advance an active order forward based on elapsed time since `placed_at`."""
    if order.status in {ORDER_STATUS_DELIVERED, ORDER_STATUS_CANCELLED}:
        return order

    current_time = _ensure_aware(now) if now is not None else _utcnow()
    placed_at = _ensure_aware(order.placed_at)
    elapsed_seconds = (current_time - placed_at).total_seconds()
    changed = False

    for threshold_sec, target_status, ts_attr in _status_thresholds():
        if elapsed_seconds < threshold_sec:
            break
        if order.status in {ORDER_STATUS_DELIVERED, ORDER_STATUS_CANCELLED}:
            break
        if target_status in ALLOWED_ORDER_TRANSITIONS.get(order.status, frozenset()):
            step_ts = placed_at + timedelta(seconds=threshold_sec)
            transition_order_status(
                db, order, target_status, at_time=step_ts, commit=False
            )
            changed = True

    if changed and commit:
        db.commit()
        db.refresh(order)
    return order


def is_order_cancellable(order: Order) -> bool:
    return order.status in CANCELLABLE_ORDER_STATUSES
