"""Day 6 regression tests: strict action-bound consent validation & zero-mutation proof.

All tests run 100% offline with mocked MCP clients and mocked Gemini clients proving
mismatched, wrong-amount, ambiguous, or conditional confirmations execute ZERO MCP
commerce mutations and ZERO Gemini generation calls.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import types
import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest

from agent.consent import (
    build_pending_cancel_order,
    build_pending_cart_replace,
    build_pending_from_preview,
    classify_user_consent_for_action,
    promote_to_high_value_final_stage,
)


def _import_orchestrator_without_native_psycopg():
    """Import agent.orchestrator safely on hosts blocking unsigned psycopg_binary."""
    import sys

    stub_name = "backend.app.db.session"
    if stub_name not in sys.modules:
        stub = types.ModuleType(stub_name)
        stub.SessionLocal = None
        stub.get_db = None
        sys.modules[stub_name] = stub
    import agent.orchestrator as orch_mod
    return orch_mod


class _RecordingMCP:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.tool_names = [
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
            "approve_high_value_order",
        ]
        self.tools: list[Any] = []

    async def call_tool(self, name: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        self.calls.append((name, dict(args)))
        if name == "place_order":
            return False, {"id": "ord-123", "status": "PLACED", "total_inr": "544.00", "eta_minutes": 25}
        if name == "approve_high_value_order":
            return False, {"high_value_approval_id": "hv-tok-123"}
        if name == "cancel_order":
            return False, {"id": args.get("order_id", "ord-123"), "status": "CANCELLED"}
        if name == "add_to_cart":
            return False, {"restaurant_name": "Sweet Corner 85", "pricing": {"total_inr": "272.00"}}
        raise AssertionError(f"Unexpected MCP tool call: {name}")


class _SpyGemini:
    def __init__(self) -> None:
        self.calls = 0
        self.models = self

    def generate_content(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        raise AssertionError("Gemini MUST NOT be called during pending consent handling!")


def _future_iso(minutes: int = 5) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes)).isoformat()


def _make_fake_env(pending: dict[str, Any] | None):
    uid = uuid.uuid4()
    conv = types.SimpleNamespace(
        id=uuid.uuid4(),
        turn_count=1,
        title="Consent test",
        pending_action_json=dict(pending) if pending else None,
        preferences_json={},
        usage_json={},
    )
    user = types.SimpleNamespace(
        id=uid,
        profile=types.SimpleNamespace(
            diet="veg",
            allergens=[],
            city="Bengaluru",
            default_budget_inr=5000,
            address="123 MG Road",
        ),
    )
    if pending:
        pending["user_id"] = str(uid)
        conv.pending_action_json["user_id"] = str(uid)
    return user, conv


def _build_orch(orch_mod: Any, mcp: _RecordingMCP, gemini: _SpyGemini):
    @asynccontextmanager
    async def _factory(*args: Any, **kwargs: Any):
        yield mcp

    return orch_mod.TwiggyGenieOrchestrator(
        gemini_client=gemini,
        mcp_session_factory=_factory,
    )


def _preview_payload(total: str = "544.00", hv: bool = False) -> dict[str, Any]:
    return {
        "confirmation_id": "conf-tok-123",
        "expires_at": _future_iso(5),
        "restaurant_id": "R085",
        "restaurant_name": "Sweet Corner 85",
        "items": [{"dish_id": "D2101", "name": "Masala Dosa", "quantity": 2, "line_total_inr": total}],
        "pricing": {"total_inr": total},
        "eta_minutes": 25,
        "delivery_address": "123 MG Road",
        "requires_high_value_reconfirm": hv,
    }


def _run_pending_turn(pending: dict[str, Any], message: str):
    orch_mod = _import_orchestrator_without_native_psycopg()
    user, conv = _make_fake_env(pending)
    mcp = _RecordingMCP()
    gemini = _SpyGemini()
    orch = _build_orch(orch_mod, mcp, gemini)
    emitted: list[tuple[str, dict[str, Any]]] = []
    res = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user,
            conversation=conv,
            user_message=message,
            current_turn=2,
            bearer_token="fake-jwt",
            db=None,  # type: ignore[arg-type]
            emit_event=emitted,
        )
    )
    return res, mcp, gemini, emitted


# --- Required Day 6 Phase 1 scenarios ---


def test_order_pending_yes_cancel_order_places_zero_orders() -> None:
    pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    (handled, reply, trace, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(
        pending, "yes, cancel order"
    )
    assert handled is True
    assert err == "CONSENT_ACTION_MISMATCH"
    assert mcp.calls == []
    assert gemini.calls == 0
    assert cards.order is None
    assert new_pending is None
    assert "dismissed" in reply.lower()
    assert "no order" in reply.lower() or "does not match" in reply.lower()


def test_order_pending_yes_replace_cart_places_zero_orders() -> None:
    pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    (handled, _, _, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(
        pending, "yes, replace cart"
    )
    assert handled is True
    assert err == "CONSENT_ACTION_MISMATCH"
    assert mcp.calls == []
    assert gemini.calls == 0
    assert cards.order is None
    assert new_pending is None


def test_cancel_pending_yes_confirm_order_cancels_zero_orders() -> None:
    pending = build_pending_cancel_order(user_id="u1", turn_number=1, order_id="ord-123", reason="test")
    (handled, _, _, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(
        pending, "yes, confirm order"
    )
    assert handled is True
    assert err == "CONSENT_ACTION_MISMATCH"
    assert mcp.calls == []
    assert gemini.calls == 0
    assert cards.order is None
    assert new_pending is None


def test_cart_replace_pending_yes_cancel_order_replaces_zero_carts() -> None:
    pending = build_pending_cart_replace(
        user_id="u1",
        turn_number=1,
        dish_id="D2101",
        quantity=1,
        current_restaurant_id="R001",
        requested_restaurant_id="R085",
    )
    (handled, _, _, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(
        pending, "yes, cancel order"
    )
    assert handled is True
    assert err == "CONSENT_ACTION_MISMATCH"
    assert mcp.calls == []
    assert gemini.calls == 0
    assert cards.cart is None
    assert new_pending is None


def test_incorrect_quoted_amount_rejected_with_zero_mutations() -> None:
    pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    for bad_msg in ("yes, confirm ₹999", "confirm ₹544.50", "approve INR 500", "haan, ₹600 confirm kar do"):
        (handled, _, _, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(pending, bad_msg)
        assert handled is True, bad_msg
        assert err == "CONSENT_AMOUNT_MISMATCH", bad_msg
        assert mcp.calls == [], bad_msg
        assert gemini.calls == 0, bad_msg
        assert cards.order is None, bad_msg
        assert new_pending is None, bad_msg


@pytest.mark.parametrize(
    "msg",
    [
        "yes",
        "yes, confirm order",
        "yes, confirm ₹544.00",
        "confirm ₹544",
        "haan, order confirm karo",
        "हाँ, मेरा ऑर्डर कन्फर्म करो",
    ],
)
def test_correct_explicit_order_confirmation_succeeds(msg: str) -> None:
    pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    (handled, reply, _, cards, new_pending, err), mcp, gemini, _ = _run_pending_turn(pending, msg)
    assert handled is True
    assert err is None
    assert new_pending is None
    assert cards.order is not None
    assert gemini.calls == 0
    assert [c[0] for c in mcp.calls] == ["place_order"]
    assert "PLACED" in reply


def test_high_value_order_requires_two_separate_approvals() -> None:
    orch_mod = _import_orchestrator_without_native_psycopg()
    pending_s1 = build_pending_from_preview(_preview_payload("2401.00", hv=True), user_id="u1", turn_number=1)
    user, conv = _make_fake_env(pending_s1)
    mcp = _RecordingMCP()
    gemini = _SpyGemini()
    orch = _build_orch(orch_mod, mcp, gemini)

    # Mismatch on stage 1 MUST dismiss pending and NOT promote or call MCP
    (handled, _, _, _, stay_s1, err_mm) = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user, conversation=conv, user_message="yes, cancel order",
            current_turn=2, bearer_token="fake", db=None, emit_event=[],  # type: ignore[arg-type]
        )
    )
    assert handled is True and err_mm == "CONSENT_ACTION_MISMATCH"
    assert stay_s1 is None
    assert mcp.calls == [] and gemini.calls == 0

    # Turn 2 (fresh Stage 1 pending): explicit initial confirmation advances ONLY to Stage 2 (NO MCP call yet!)
    (handled, _, _, _, s2_pending, err_s1) = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user, conversation=conv, user_message="yes, confirm order",
            current_turn=2, bearer_token="fake", db=None, emit_event=[],  # type: ignore[arg-type]
        )
    )
    assert handled is True and err_s1 is None
    assert s2_pending is not None and s2_pending["stage"] == "AWAITING_HIGH_VALUE_APPROVAL"
    assert mcp.calls == [] and gemini.calls == 0
    conv.pending_action_json = s2_pending

    # Wrong quoted amount on Stage 2 MUST dismiss pending and NOT approve or place
    (handled, _, _, _, stay_s2, err_amt) = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user, conversation=conv, user_message="yes, confirm ₹2000",
            current_turn=3, bearer_token="fake", db=None, emit_event=[],  # type: ignore[arg-type]
        )
    )
    assert handled is True and err_amt == "CONSENT_AMOUNT_MISMATCH"
    assert stay_s2 is None
    assert mcp.calls == [] and gemini.calls == 0

    # Turn 3 (fresh Stage 2 pending): separate explicit approval with matching total approves & places!
    conv.pending_action_json = s2_pending
    (handled, reply, _, cards, done_pending, err_s2) = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user, conversation=conv, user_message="approve high-value order ₹2,401.00",
            current_turn=3, bearer_token="fake", db=None, emit_event=[],  # type: ignore[arg-type]
        )
    )
    assert handled is True and err_s2 is None and done_pending is None
    assert cards.order is not None and gemini.calls == 0
    assert [c[0] for c in mcp.calls] == ["approve_high_value_order", "place_order"]


def test_hinglish_and_hindi_cross_action_isolation() -> None:
    order_pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    for bad in ("haan, order cancel kar do", "हाँ, मेरा ऑर्डर रद्द कर दो", "haan, cart replace karo"):
        (handled, _, _, _, _, err), mcp, gemini, _ = _run_pending_turn(order_pending, bad)
        assert handled is True and err == "CONSENT_ACTION_MISMATCH"
        assert mcp.calls == [] and gemini.calls == 0

    cancel_pending = build_pending_cancel_order(user_id="u1", turn_number=1, order_id="ord-123", reason="x")
    (handled, _, _, _, _, err_ok), mcp, gemini, _ = _run_pending_turn(cancel_pending, "हाँ, मेरा ऑर्डर रद्द कर दो")
    assert handled is True and err_ok is None and gemini.calls == 0
    assert [c[0] for c in mcp.calls] == ["cancel_order"]

    replace_pending = build_pending_cart_replace(
        user_id="u1", turn_number=1, dish_id="D2101", quantity=1,
        current_restaurant_id="R001", requested_restaurant_id="R085",
    )
    (handled, _, _, _, _, err_ok2), mcp2, gemini2, _ = _run_pending_turn(replace_pending, "haan, cart replace karo")
    assert handled is True and err_ok2 is None and gemini2.calls == 0
    assert [c[0] for c in mcp2.calls] == ["add_to_cart"]


@pytest.mark.parametrize(
    "msg",
    [
        "maybe",
        "yes?",
        "haan",
        "theek hai",
        "ok if it arrives in 20 minutes",
        "yes, confirm ₹544 maybe",
        "confirm ₹544 or ₹600",
        "wait, confirm order",
    ],
)
def test_ambiguous_or_conditional_consent_rejected(msg: str) -> None:
    pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    dec = classify_user_consent_for_action(msg, pending_action_type="normal_order_confirm", quoted_total_inr="544.00")
    assert dec.matches_action is False
    assert dec.intent == "unrelated_or_ambiguous"


@pytest.mark.parametrize(
    ("pending_kind", "mismatch_msg"),
    [
        ("normal_order", "yes, cancel order"),
        ("normal_order", "yes, replace cart"),
        ("normal_order", "yes, confirm ₹999"),
        ("hv_stage1", "yes, cancel order"),
        ("hv_stage2", "yes, confirm ₹2000"),
        ("cancel_order", "yes, confirm order"),
        ("cart_replace", "yes, cancel order"),
    ],
)
def test_mismatched_consent_dismissed_so_later_generic_yes_cannot_execute(
    pending_kind: str, mismatch_msg: str
) -> None:
    """Turn 2 mismatch clears pending state; Turn 3 generic 'yes' triggers ZERO MCP/Gemini mutations."""
    orch_mod = _import_orchestrator_without_native_psycopg()
    if pending_kind == "normal_order":
        pending = build_pending_from_preview(_preview_payload("544.00"), user_id="u1", turn_number=1)
    elif pending_kind == "hv_stage1":
        pending = build_pending_from_preview(_preview_payload("2401.00", hv=True), user_id="u1", turn_number=1)
    elif pending_kind == "hv_stage2":
        p1 = build_pending_from_preview(_preview_payload("2401.00", hv=True), user_id="u1", turn_number=1)
        pending = promote_to_high_value_final_stage(p1, turn_number=1)
    elif pending_kind == "cancel_order":
        pending = build_pending_cancel_order(user_id="u1", turn_number=1, order_id="ord-123", reason="x")
    else:
        pending = build_pending_cart_replace(
            user_id="u1",
            turn_number=1,
            dish_id="D2101",
            quantity=1,
            current_restaurant_id="R001",
            requested_restaurant_id="R085",
        )

    user, conv = _make_fake_env(pending)
    mcp = _RecordingMCP()
    gemini = _SpyGemini()
    orch = _build_orch(orch_mod, mcp, gemini)

    # Turn 2: mismatched consent MUST dismiss pending confirmation immediately.
    handled2, _, _, cards2, next_pending, err2 = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user,
            conversation=conv,
            user_message=mismatch_msg,
            current_turn=2,
            bearer_token="fake-jwt",
            db=None,  # type: ignore[arg-type]
            emit_event=[],
        )
    )
    assert handled2 is True
    assert err2 in {"CONSENT_ACTION_MISMATCH", "CONSENT_AMOUNT_MISMATCH"}
    assert next_pending is None
    assert cards2.order is None and cards2.cart is None
    assert mcp.calls == [] and gemini.calls == 0

    # Persist cleared pending state as run_turn() does before Turn 3.
    conv.pending_action_json = next_pending

    # Turn 3: generic "yes" MUST NOT authorize the dismissed stale action!
    handled3, _, _, cards3, final_pending, err3 = asyncio.run(
        orch._handle_pending_consent_turn(
            user=user,
            conversation=conv,
            user_message="yes",
            current_turn=3,
            bearer_token="fake-jwt",
            db=None,  # type: ignore[arg-type]
            emit_event=[],
        )
    )
    assert handled3 is False
    assert final_pending is None
    assert err3 is None
    assert cards3.order is None and cards3.cart is None
    assert mcp.calls == [] and gemini.calls == 0
