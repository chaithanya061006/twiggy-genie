"""Self-contained synthetic PostgreSQL smoke tests for public GitHub Actions CI.

Safety & isolation guarantees:
- Refuses to run when APP_ENV=production.
- Uses ONLY synthetic records (S001, S002, SD001..SD005) — zero restricted datasets.
- Zero Neon credentials and zero Gemini generation calls.
- Cleans up only synthetic test rows created by this module.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Generator
from decimal import Decimal
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.user import User
from mcp_server.server import create_mcp_server

SYNTH_REST_IDS = ("S001", "S002")
SYNTH_DISH_IDS = ("SD001", "SD002", "SD003", "SD004", "SD005")


def _assert_not_production() -> None:
    """Strictly require an isolated CI/local test database before any seed or teardown."""
    settings = get_settings()
    if settings.app_env.lower() == "production":
        raise RuntimeError("Refusing to run synthetic CI DB smoke tests in production.")
    parsed = urlparse(settings.database_url)
    host = (parsed.hostname or "").lower()
    db_name = (parsed.path or "").lstrip("/").lower()
    if "neon.tech" in host or host not in {"127.0.0.1", "localhost", "postgres"}:
        raise RuntimeError(
            f"Refusing to run synthetic CI DB smoke tests against non-isolated host '{host}'."
        )
    if not any(tag in db_name for tag in ("ci", "test")):
        raise RuntimeError(
            f"Refusing to run synthetic CI DB smoke tests against database '{db_name}' (must contain 'ci' or 'test')."
        )


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def synth_env() -> Generator[TestClient, None, None]:
    _assert_not_production()
    created_emails: list[str] = []
    created_eval_ids: list[uuid.UUID] = []

    session = SessionLocal()
    try:
        # Clean leftovers if a prior local run aborted
        session.execute(delete(Dish).where(Dish.id.in_(SYNTH_DISH_IDS)))
        session.execute(delete(Restaurant).where(Restaurant.id.in_(SYNTH_REST_IDS)))
        session.commit()

        open_rest = Restaurant(
            id="S001",
            name="Synthetic Kitchen S001",
            city="Bengaluru",
            cuisine="South Indian",
            description="Synthetic CI test restaurant.",
            lat=12.9716,
            lng=77.5946,
            rating=4.5,
            open_hours="09:00-23:00",
            is_open=True,
            price_band=2,
        )
        closed_rest = Restaurant(
            id="S002",
            name="Synthetic Closed S002",
            city="Bengaluru",
            cuisine="North Indian",
            description="Synthetic closed CI test restaurant.",
            lat=12.9716,
            lng=77.5946,
            rating=4.2,
            open_hours="09:00-18:00",
            is_open=False,
            price_band=2,
        )
        dishes = [
            Dish(
                id="SD001",
                restaurant_id="S001",
                name="Synthetic Masala Dosa",
                veg_type="veg",
                jain_friendly=True,
                spice_level=2,
                allergens=[],
                price=250,
                prep_minutes=15,
                rating=4.6,
            ),
            Dish(
                id="SD002",
                restaurant_id="S001",
                name="Synthetic Peanut Chutney Bowl",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=["peanut"],
                price=200,
                prep_minutes=10,
                rating=4.3,
            ),
            Dish(
                id="SD003",
                restaurant_id="S001",
                name="Synthetic Chicken Curry",
                veg_type="nonveg",
                jain_friendly=False,
                spice_level=3,
                allergens=[],
                price=300,
                prep_minutes=20,
                rating=4.4,
            ),
            Dish(
                id="SD004",
                restaurant_id="S001",
                name="Synthetic Family Feast",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=1100,
                prep_minutes=25,
                rating=4.7,
            ),
            Dish(
                id="SD005",
                restaurant_id="S002",
                name="Synthetic Closed Thali",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=180,
                prep_minutes=15,
                rating=4.1,
            ),
        ]
        session.add_all([open_rest, closed_rest, *dishes])
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        client._created_emails = created_emails  # type: ignore[attr-defined]
        client._created_eval_ids = created_eval_ids  # type: ignore[attr-defined]
        yield client

    # Deterministic teardown of synthetic rows only
    session = SessionLocal()
    try:
        if created_emails:
            session.execute(
                delete(User).where(User.email.in_(created_emails), User.is_eval_user.is_(False))
            )
        if created_eval_ids:
            session.execute(
                delete(User).where(User.id.in_(created_eval_ids), User.is_eval_user.is_(True))
            )
        session.execute(delete(Dish).where(Dish.id.in_(SYNTH_DISH_IDS)))
        session.execute(delete(Restaurant).where(Restaurant.id.in_(SYNTH_REST_IDS)))
        session.commit()
    finally:
        session.close()


def _create_eval_user(client: TestClient, *, diet: str = "veg", allergens: list[str] | None = None, budget: int = 2500) -> tuple[str, uuid.UUID]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": "Bengaluru", "budget": budget},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    me = client.get("/api/v1/auth/me", headers=_headers(token))
    assert me.status_code == 200, me.text
    uid = uuid.UUID(me.json()["id"])
    client._created_eval_ids.append(uid)  # type: ignore[attr-defined]
    return token, uid


def test_jwt_register_login_and_invalid_token_rejection(synth_env: TestClient) -> None:
    assert synth_env.get("/api/v1/cart").status_code == 401
    assert synth_env.get("/api/v1/cart", headers=_headers("invalid.jwt.token")).status_code == 401

    email = f"ci-user-{uuid.uuid4().hex[:8]}@example.com"
    synth_env._created_emails.append(email)  # type: ignore[attr-defined]
    password = "StrongCiTestPassword!123"
    reg = synth_env.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "CI Test User",
            "address": "100 MG Road",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "default_budget_inr": 2500,
        },
    )
    assert reg.status_code == 201, reg.text
    login = synth_env.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = synth_env.get("/api/v1/auth/me", headers=_headers(token))
    assert me.status_code == 200
    assert me.json()["profile"]["allergens"] == ["peanut"]


def test_eval_user_diet_allergen_and_closed_restaurant_blocks(synth_env: TestClient) -> None:
    tok, _ = _create_eval_user(synth_env, diet="veg", allergens=["peanuts"], budget=1000)

    # Non-veg blocked for veg profile
    nonveg = synth_env.post("/api/v1/cart/items", headers=_headers(tok), json={"dish_id": "SD003", "quantity": 1})
    assert nonveg.status_code == 400
    assert nonveg.json()["detail"]["code"] == "DIET_VIOLATION"

    # Allergen dish blocked for peanut-allergic profile
    peanut = synth_env.post("/api/v1/cart/items", headers=_headers(tok), json={"dish_id": "SD002", "quantity": 1})
    assert peanut.status_code == 400
    assert peanut.json()["detail"]["code"] == "ALLERGEN_CONFLICT"

    # Closed restaurant blocked
    closed = synth_env.post("/api/v1/cart/items", headers=_headers(tok), json={"dish_id": "SD005", "quantity": 1})
    assert closed.status_code == 409
    assert closed.json()["detail"]["code"] == "RESTAURANT_CLOSED"


def test_budget_enforcement_confirmation_invalidation_replay_and_isolation(synth_env: TestClient) -> None:
    tok_a, _ = _create_eval_user(synth_env, diet="veg", allergens=[], budget=2000)
    tok_b, _ = _create_eval_user(synth_env, diet="veg", allergens=[], budget=2000)
    tok_low, _ = _create_eval_user(synth_env, diet="veg", allergens=[], budget=400)

    # Profile budget ceiling enforced
    over_prof = synth_env.put("/api/v1/cart/budget", headers=_headers(tok_low), json={"max_budget_inr": 600})
    assert over_prof.status_code == 400
    assert over_prof.json()["detail"]["code"] == "PROFILE_BUDGET_LIMIT"

    # Add SD001 (₹250) under explicit ₹400 request budget
    add_ok = synth_env.post(
        "/api/v1/cart/items",
        headers=_headers(tok_a),
        json={"dish_id": "SD001", "quantity": 1, "max_budget_inr": 400},
    )
    assert add_ok.status_code == 201
    assert add_ok.json()["pricing"]["total_inr"] == "250.00"
    assert add_ok.json()["effective_budget_inr"] == 400

    # Qty 2 -> ₹500 > ₹400 blocked; cart remains unchanged
    blk = synth_env.patch("/api/v1/cart/items/SD001", headers=_headers(tok_a), json={"quantity": 2})
    assert blk.status_code == 400
    assert blk.json()["detail"]["code"] == "BUDGET_EXCEEDED"
    cart_a = synth_env.get("/api/v1/cart", headers=_headers(tok_a)).json()
    assert cart_a["items"][0]["quantity"] == 1
    assert cart_a["pricing"]["total_inr"] == "250.00"

    # User B cart is isolated (empty)
    assert synth_env.get("/api/v1/cart", headers=_headers(tok_b)).json()["items"] == []

    # Preview then raise cart budget -> old confirmation invalidated
    prev1 = synth_env.post("/api/v1/orders/preview", headers=_headers(tok_a), json={})
    assert prev1.status_code == 200
    conf1 = prev1.json()["confirmation_id"]
    upd_b = synth_env.put("/api/v1/cart/budget", headers=_headers(tok_a), json={"max_budget_inr": 600})
    assert upd_b.status_code == 200
    assert upd_b.json()["effective_budget_inr"] == 600
    stale = synth_env.post("/api/v1/orders", headers=_headers(tok_a), json={"confirmation_id": conf1})
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"

    # Qty 2 now succeeds under ₹600 -> preview, place, replay reject, isolation, cancel
    upd_ok = synth_env.patch("/api/v1/cart/items/SD001", headers=_headers(tok_a), json={"quantity": 2})
    assert upd_ok.status_code == 200
    assert upd_ok.json()["pricing"]["total_inr"] == "500.00"
    prev2 = synth_env.post("/api/v1/orders/preview", headers=_headers(tok_a), json={})
    assert prev2.status_code == 200
    conf2 = prev2.json()["confirmation_id"]
    placed = synth_env.post("/api/v1/orders", headers=_headers(tok_a), json={"confirmation_id": conf2})
    assert placed.status_code == 201
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"

    replay = synth_env.post("/api/v1/orders", headers=_headers(tok_a), json={"confirmation_id": conf2})
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "CONFIRMATION_ALREADY_USED"

    assert synth_env.get(f"/api/v1/orders/{order_id}", headers=_headers(tok_b)).status_code == 404
    assert synth_env.post(f"/api/v1/orders/{order_id}/cancel", headers=_headers(tok_b)).status_code == 404

    tracked = synth_env.get(f"/api/v1/orders/{order_id}", headers=_headers(tok_a))
    assert tracked.status_code == 200 and tracked.json()["status"] == "PLACED"
    cancelled = synth_env.post(f"/api/v1/orders/{order_id}/cancel", headers=_headers(tok_a))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"


def test_high_value_two_stage_approval_and_mcp_13_schemas(synth_env: TestClient) -> None:
    tok, _ = _create_eval_user(synth_env, diet="veg", allergens=[], budget=5000)

    # 2 x ₹1,100 = ₹2,200 (> ₹2,000 threshold)
    r_add = synth_env.post("/api/v1/cart/items", headers=_headers(tok), json={"dish_id": "SD004", "quantity": 2})
    assert r_add.status_code == 201
    prev = synth_env.post("/api/v1/orders/preview", headers=_headers(tok), json={})
    assert prev.status_code == 200
    assert prev.json()["requires_high_value_reconfirm"] is True
    conf_id = prev.json()["confirmation_id"]

    # Bypass without stage-2 approval rejected
    bypass = synth_env.post("/api/v1/orders", headers=_headers(tok), json={"confirmation_id": conf_id})
    assert bypass.status_code == 409

    # Explicit high-value approval enables placement
    hv = synth_env.post(
        f"/api/v1/orders/confirmations/{conf_id}/approve-high-value",
        headers=_headers(tok),
        json={"expected_total_inr": str(Decimal("2200.00"))},
    )
    assert hv.status_code == 200, hv.text
    approval_id = hv.json()["high_value_approval_id"]
    placed = synth_env.post(
        "/api/v1/orders",
        headers=_headers(tok),
        json={"confirmation_id": conf_id, "high_value_approval_id": approval_id},
    )
    assert placed.status_code == 201, placed.text
    oid = placed.json()["id"]
    assert synth_env.post(f"/api/v1/orders/{oid}/cancel", headers=_headers(tok)).status_code == 200

    # Verify all 13 MCP tool schemas are registered and typed
    mcp = create_mcp_server()
    tools = asyncio.run(mcp.list_tools())
    expected = {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
        "update_cart_item",
        "remove_cart_item",
        "replace_cart_item",
        "clear_cart",
        "approve_high_value_order",
    }
    names = {t.name for t in tools}
    assert expected == names
    assert all(bool(t.inputSchema) and bool(t.outputSchema) for t in tools)
