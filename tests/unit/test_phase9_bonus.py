"""Phase 9 pure-Python unit tests (zero DB dependency, safe with --noconftest).

Covers:
1. Hinglish & Devanagari Hindi consent classification (casual acknowledgements rejected).
2. Time-of-day meal band classification (all 5 windows across 0-23h).
3. Weather bucket classification, cache hit/TTL expiry, and Open-Meteo failure fallback.
4. Group ordering safety helpers (personal vs shared consumer union of allergens & strictest diet,
   SHA-256 invite token hashing, snapshot hash mutation invalidation).
5. Additive Alembic migration AST integrity & downgrade().
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

import pytest

from agent.consent import classify_user_consent
from backend.app.core.security import generate_opaque_token, hash_token
from backend.app.services import recommendations as rec_svc
from backend.app.services.group import _resolve_item_constraints, _snapshot_hash


# ---------------------------------------------------------------------------
# 1. Hinglish & Hindi Consent Classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "casual_msg",
    [
        "haan",
        "Haan",
        "ha",
        "han",
        "haan ji",
        "theek hai",
        "thik hai",
        "accha",
        "achha",
        "chalo",
        "sahi hai",
        "chalega",
        "ok hai",
        "हाँ",
        "ठीक है",
        "अच्छा",
        "चलो",
        "सही है",
        "haan shayad",
        "haan lekin price kam karo",
        "theek hai?",
        "baad mein dekhte hain",
    ],
)
def test_casual_or_hedged_hinglish_never_confirms(casual_msg: str) -> None:
    assert classify_user_consent(casual_msg) == "unrelated_or_ambiguous"


@pytest.mark.parametrize(
    "explicit_msg",
    [
        "haan, order confirm karo",
        "haan order confirm kar do",
        "ji, mera order approve kar dijiye",
        "order confirm karo",
        "haan, cart replace karo",
        "हाँ, मेरा ऑर्डर कन्फर्म करो",
        "जी, ऑर्डर अप्रूव कर दीजिए",
        "yes, confirm order",
    ],
)
def test_explicit_hinglish_and_hindi_confirmations(explicit_msg: str) -> None:
    assert classify_user_consent(explicit_msg) == "affirmative"


@pytest.mark.parametrize(
    "reject_msg",
    [
        "nahi",
        "nahin",
        "mat karo",
        "rehne do",
        "ruko",
        "band karo",
        "nahi chahiye",
        "नहीं",
        "मत करो",
        "रहने दो",
        "no, don't place",
    ],
)
def test_hinglish_and_hindi_rejections(reject_msg: str) -> None:
    assert classify_user_consent(reject_msg) == "negative"


# ---------------------------------------------------------------------------
# 2. Time-of-Day Bands (0-23h)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "expected_id"),
    [
        (6, "breakfast"),
        (10, "breakfast"),
        (11, "lunch"),
        (14, "lunch"),
        (15, "evening_snacks"),
        (18, "evening_snacks"),
        (19, "dinner"),
        (22, "dinner"),
        (23, "late_night"),
        (0, "late_night"),
        (5, "late_night"),
    ],
)
def test_classify_time_period_all_windows(hour: int, expected_id: str) -> None:
    period = rec_svc.classify_time_period(hour)
    assert period["id"] == expected_id


# ---------------------------------------------------------------------------
# 3. Weather Classification, Caching & Graceful Fallback
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("temp", "code", "expected_bucket"),
    [
        (26.0, 61, "rainy"),
        (28.0, 95, "rainy"),
        (35.0, 0, "hot"),
        (16.0, 1, "cold"),
        (24.0, 45, "cold"),
        (25.0, 0, "pleasant"),
        (24.0, 2, "pleasant"),
    ],
)
def test_classify_weather_bucket(temp: float, code: int, expected_bucket: str) -> None:
    bucket, _label = rec_svc.classify_weather_bucket(temp, code)
    assert bucket == expected_bucket


def test_weather_cache_hit_and_failure_fallback() -> None:
    rec_svc.clear_weather_cache()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"current": {"temperature_2m": 22.5, "weather_code": 63}}

    with patch("backend.app.services.recommendations.httpx.get", return_value=fake_resp) as mock_get:
        first = rec_svc.fetch_weather_for_coords(12.97, 77.59, cache_key="city:Bengaluru")
        second = rec_svc.fetch_weather_for_coords(12.97, 77.59, cache_key="city:Bengaluru")
        assert mock_get.call_count == 1
        assert first is not None and first["bucket"] == "rainy"
        assert second is not None and second["source"] == "open-meteo"
        assert "Open-Meteo" in first["attribution"]

    # On failure for an uncached key, must return None (never invent weather)
    rec_svc.clear_weather_cache()
    with patch("backend.app.services.recommendations.httpx.get", side_effect=RuntimeError("offline")):
        missed = rec_svc.fetch_weather_for_coords(19.07, 72.87, cache_key="city:Mumbai")
        assert missed is None


def test_get_weather_recommendations_falls_back_to_time_picks() -> None:
    rec_svc.clear_weather_cache()
    with (
        patch("backend.app.services.recommendations.fetch_weather_for_coords", return_value=None),
        patch(
            "backend.app.services.recommendations.get_time_recommendations",
            return_value={
                "city": "Bengaluru",
                "period_label": "Dinner",
                "dishes": [{"id": "D0001", "name": "Masala Dosa"}],
            },
        ),
    ):
        res = rec_svc.get_weather_recommendations(MagicMock(), user=None, city="Bengaluru")
        assert res["weather"] is None
        assert res["fallback_used"] is True
        assert "Dinner" in res["label"]
        assert len(res["dishes"]) == 1


# ---------------------------------------------------------------------------
# 4. Group Ordering Safety Helpers
# ---------------------------------------------------------------------------


def test_group_personal_vs_shared_constraint_union() -> None:
    p_nonveg = SimpleNamespace(id=uuid.uuid4(), diet_snapshot="nonveg", allergens_snapshot=["shellfish"])
    p_jain = SimpleNamespace(id=uuid.uuid4(), diet_snapshot="jain", allergens_snapshot=["peanut"])
    p_veg = SimpleNamespace(id=uuid.uuid4(), diet_snapshot="veg", allergens_snapshot=["dairy"])
    group = SimpleNamespace(participants=[p_nonveg, p_jain, p_veg])

    # Personal item uses only owner's rules
    diet, alg = _resolve_item_constraints(group, p_nonveg, is_shared=False, shared_consumer_ids=None)
    assert diet == "nonveg"
    assert alg == ["shellfish"]

    # Shared subset (nonveg + veg) => veg + union(dairy, shellfish)
    diet, alg = _resolve_item_constraints(
        group, p_nonveg, is_shared=True, shared_consumer_ids=[str(p_nonveg.id), str(p_veg.id)]
    )
    assert diet == "veg"
    assert alg == ["dairy", "shellfish"]

    # Shared with everyone (empty list) => jain + union(dairy, peanut, shellfish)
    diet, alg = _resolve_item_constraints(group, p_nonveg, is_shared=True, shared_consumer_ids=[])
    assert diet == "jain"
    assert alg == ["dairy", "peanut", "shellfish"]


def test_group_invite_token_hashed_only() -> None:
    token = generate_opaque_token()
    digest = hash_token(token)
    assert token != digest
    assert len(digest) == 64
    assert hash_token(token) == digest


def test_group_snapshot_hash_changes_on_cart_or_participant_mutation() -> None:
    p1 = SimpleNamespace(id=uuid.uuid4(), diet_snapshot="veg", allergens_snapshot=["peanut"])
    dish = SimpleNamespace(id="D0001", price=200)
    item = SimpleNamespace(
        id=uuid.uuid4(),
        dish_id="D0001",
        quantity=1,
        unit_price_inr=200,
        is_shared=False,
        shared_consumer_ids=[],
        dish=dish,
    )
    g = SimpleNamespace(restaurant_id="R001", active_budget_inr=1000, participants=[p1], items=[item])
    h1 = _snapshot_hash(g)

    item.quantity = 2
    h2 = _snapshot_hash(g)
    assert h1 != h2

    item.quantity = 1
    assert _snapshot_hash(g) == h1

    p1.allergens_snapshot = ["peanut", "dairy"]
    assert _snapshot_hash(g) != h1


# ---------------------------------------------------------------------------
# 5. Alembic Migration Integrity
# ---------------------------------------------------------------------------


def test_phase9_migration_has_upgrade_downgrade_and_parent() -> None:
    path = Path("backend/alembic/versions/a9f31c2e7b10_phase9_group_orders.py")
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    func_names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert "upgrade" in func_names
    assert "downgrade" in func_names
    assert 'down_revision = "64ee8ceed285"' in src
    assert "group_sessions" in src
    assert "group_participants" in src
    assert "group_cart_items" in src
    assert "group_confirmations" in src


# ---------------------------------------------------------------------------
# 6. G2 Past-Order Preference Memory (Pure Logic + Migration)
# ---------------------------------------------------------------------------


def test_g2_preference_memory_new_user_and_disabled() -> None:
    from backend.app.services.preferences import compute_order_preferences_from_orders

    empty = compute_order_preferences_from_orders([])
    assert empty["enabled"] is True
    assert empty["has_history"] is False
    assert empty["order_count"] == 0
    assert empty["frequently_ordered_dishes"] == []
    assert empty["favourite_restaurants"] == []
    assert empty["typical_spending_range_inr"] is None

    disabled = compute_order_preferences_from_orders([], enabled=False)
    assert disabled["enabled"] is False
    assert disabled["has_history"] is False


def test_g2_preference_memory_aggregates_and_respects_cleared_at_and_cancelled() -> None:
    from datetime import datetime, timezone
    from decimal import Decimal
    from backend.app.services.preferences import compute_order_preferences_from_orders

    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 15, 19, 0, tzinfo=timezone.utc)
    t4 = datetime(2026, 12, 20, 20, 0, tzinfo=timezone.utc)

    o_old = SimpleNamespace(
        id=uuid.uuid4(),
        status="DELIVERED",
        placed_at=t1,
        restaurant_id="R001",
        restaurant_name_snapshot="Old Kitchen",
        total_inr=Decimal("180.00"),
        items=[SimpleNamespace(dish_id="D0001", dish_name_snapshot="Idli", quantity=1, unit_price_inr=Decimal("180.00"))],
    )
    o_cancelled = SimpleNamespace(
        id=uuid.uuid4(),
        status="CANCELLED",
        placed_at=t3,
        restaurant_id="R099",
        restaurant_name_snapshot="Cancelled Place",
        total_inr=Decimal("999.00"),
        items=[SimpleNamespace(dish_id="D0999", dish_name_snapshot="Never Count", quantity=5, unit_price_inr=Decimal("199.80"))],
    )
    o_recent_1 = SimpleNamespace(
        id=uuid.uuid4(),
        status="DELIVERED",
        placed_at=t3,
        restaurant_id="R002",
        restaurant_name_snapshot="Spice Route",
        total_inr=Decimal("400.00"),
        items=[SimpleNamespace(dish_id="D0010", dish_name_snapshot="Masala Dosa", quantity=2, unit_price_inr=Decimal("200.00"))],
    )
    o_recent_2 = SimpleNamespace(
        id=uuid.uuid4(),
        status="PLACED",
        placed_at=t4,
        restaurant_id="R002",
        restaurant_name_snapshot="Spice Route",
        total_inr=Decimal("600.00"),
        items=[SimpleNamespace(dish_id="D0010", dish_name_snapshot="Masala Dosa", quantity=3, unit_price_inr=Decimal("200.00"))],
    )

    res = compute_order_preferences_from_orders(
        [o_old, o_cancelled, o_recent_1, o_recent_2],
        enabled=True,
        cleared_at=t2,
    )
    assert res["has_history"] is True
    assert res["order_count"] == 2
    assert res["favourite_restaurants"][0]["restaurant_id"] == "R002"
    assert res["favourite_restaurants"][0]["order_count"] == 2
    assert res["frequently_ordered_dishes"][0]["dish_id"] == "D0010"
    assert res["frequently_ordered_dishes"][0]["typical_quantity"] == 2  # round((2+3)/2)=2 (banker's rounding)
    assert res["typical_spending_range_inr"] == {
        "min_inr": "400.00",
        "max_inr": "600.00",
        "avg_inr": "500.00",
    }
    assert len(res["recently_ordered_meals"]) == 2
    assert all(m["restaurant_id"] != "R099" for m in res["recently_ordered_meals"])


def test_g2_migration_integrity() -> None:
    path = Path("backend/alembic/versions/b4e2d9c1f033_g2_preference_memory_controls.py")
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    func_names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert "upgrade" in func_names
    assert "downgrade" in func_names
    assert 'down_revision = "a9f31c2e7b10"' in src
    assert "preference_memory_enabled" in src
    assert "preference_memory_cleared_at" in src


def test_group_service_locks_root_table_only_for_postgres_outer_joins() -> None:
    src = Path("backend/app/services/group.py").read_text(encoding="utf-8")
    assert "with_for_update(of=GroupSession)" in src
    assert src.count("with_for_update(of=GroupSession)") >= 2
