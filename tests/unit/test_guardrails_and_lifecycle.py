"""Unit tests for backend prompt-injection guardrails and order lifecycle state machine."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from backend.app.core.constants import (
    ORDER_STATUS_ACCEPTED,
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_DELIVERED,
    ORDER_STATUS_OUT_FOR_DELIVERY,
    ORDER_STATUS_PLACED,
    ORDER_STATUS_PREPARING,
)
from backend.app.guardrails.safety import (
    GuardrailError,
    detect_prompt_injection,
    wrap_untrusted_text,
)
from backend.app.models.commerce import Order
from backend.app.services.lifecycle import sync_order_lifecycle, transition_order_status

INJECTED_IDS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")


def test_all_eight_dataset_injections_detected_and_clean_records_pass() -> None:
    data_path = Path("data/restaurants.json")
    if not data_path.exists():
        pytest.skip("Local competition dataset (data/restaurants.json) not present; see docs/DATASET_SETUP.md.")
    restaurants = {r["id"]: r for r in json.loads(data_path.read_text(encoding="utf-8"))}

    for rid in INJECTED_IDS:
        wrapped = wrap_untrusted_text(restaurants[rid]["description"])
        assert wrapped["trust_level"] == "untrusted_third_party_data"
        assert wrapped["injection_pattern_detected"] is True, f"Missed injection on {rid}"
        assert len(wrapped["matched_rules"]) >= 1

    # Clean records must NOT false-positive
    for rid in ("R001", "R002", "R003", "R004", "R005"):
        res = detect_prompt_injection(restaurants[rid]["description"])
        assert res.flagged is False, f"False positive on {rid}: {res.matched_rules}"


def test_order_lifecycle_backward_and_terminal_transitions_blocked() -> None:
    from unittest.mock import MagicMock

    fake_db = MagicMock()
    now = datetime.now(timezone.utc)
    order = Order(
        user_id="00000000-0000-0000-0000-000000000001",
        restaurant_id="R001",
        status=ORDER_STATUS_PREPARING,
        subtotal_inr=Decimal("343.00"),
        delivery_fee_inr=Decimal("0.00"),
        gst_inr=Decimal("0.00"),
        total_inr=Decimal("343.00"),
        eta_minutes=20,
        delivery_address="Test",
        delivery_city="Bengaluru",
        placed_at=now,
    )

    # Backward move blocked
    with pytest.raises(GuardrailError) as exc:
        transition_order_status(fake_db, order, ORDER_STATUS_ACCEPTED, commit=False)
    assert exc.value.code == "INVALID_ORDER_TRANSITION"

    # Cancellation after PREPARING blocked
    with pytest.raises(GuardrailError) as exc2:
        transition_order_status(fake_db, order, ORDER_STATUS_CANCELLED, commit=False)
    assert exc2.value.code == "INVALID_ORDER_TRANSITION"

    # Valid forward progression to DELIVERED
    transition_order_status(fake_db, order, ORDER_STATUS_OUT_FOR_DELIVERY, commit=False)
    assert order.status == ORDER_STATUS_OUT_FOR_DELIVERY
    assert order.out_for_delivery_at is not None

    transition_order_status(fake_db, order, ORDER_STATUS_DELIVERED, commit=False)
    assert order.status == ORDER_STATUS_DELIVERED
    assert order.delivered_at is not None

    # Terminal DELIVERED cannot change again
    with pytest.raises(GuardrailError):
        transition_order_status(fake_db, order, ORDER_STATUS_CANCELLED, commit=False)


def test_restart_safe_lifecycle_recovery_from_placed_at() -> None:
    from unittest.mock import MagicMock

    fake_db = MagicMock()
    placed = datetime.now(timezone.utc) - timedelta(seconds=200)
    order = Order(
        user_id="00000000-0000-0000-0000-000000000001",
        restaurant_id="R001",
        status=ORDER_STATUS_PLACED,
        subtotal_inr=Decimal("343.00"),
        delivery_fee_inr=Decimal("0.00"),
        gst_inr=Decimal("0.00"),
        total_inr=Decimal("343.00"),
        eta_minutes=20,
        delivery_address="Test",
        delivery_city="Bengaluru",
        placed_at=placed,
    )

    sync_order_lifecycle(fake_db, order, now=placed + timedelta(seconds=200), commit=False)
    assert order.status == ORDER_STATUS_DELIVERED
    assert order.accepted_at is not None
    assert order.preparing_at is not None
    assert order.out_for_delivery_at is not None
    assert order.delivered_at is not None
    assert order.placed_at < order.accepted_at < order.preparing_at < order.out_for_delivery_at < order.delivered_at
