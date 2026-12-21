"""Comprehensive Phase 3 integration & concurrency tests against live Neon PostgreSQL."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.security import decode_access_token, hash_token
from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.commerce import Order, OrderConfirmation
from backend.app.models.user import User
from backend.app.services import commerce as commerce_svc


def _eval_user(
    client: TestClient,
    created_user_ids: list[uuid.UUID],
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = None,
) -> tuple[str, dict[str, str], uuid.UUID]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    created_user_ids.append(uid)
    return token, {"Authorization": f"Bearer {token}"}, uid


def test_cart_crud_duplicate_dish_ids_and_zero_arbitrary_fees(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    """Exact dish IDs (D0003 vs D0004 duplicate Rava Upma), CRUD, and exact dataset prices."""
    _, headers, _ = _eval_user(client, created_user_ids, diet="jain", allergens=[])

    # D0003 (₹343) and D0004 (₹286) are both named "Rava Upma" in R001
    add1 = client.post("/api/v1/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=headers)
    assert add1.status_code == 201, add1.text
    add2 = client.post("/api/v1/cart/items", json={"dish_id": "D0004", "quantity": 2}, headers=headers)
    assert add2.status_code == 201, add2.text

    cart = add2.json()
    assert cart["item_count"] == 2
    assert cart["total_quantity"] == 3
    assert Decimal(cart["pricing"]["subtotal_inr"]) == Decimal("343.00") + Decimal("286.00") * 2
    assert Decimal(cart["pricing"]["delivery_fee_inr"]) == Decimal("0.00")
    assert Decimal(cart["pricing"]["gst_inr"]) == Decimal("0.00")
    assert Decimal(cart["pricing"]["total_inr"]) == Decimal(cart["pricing"]["subtotal_inr"])

    # Update quantity of D0003 only
    upd = client.patch("/api/v1/cart/items/D0003", json={"quantity": 2}, headers=headers)
    assert upd.status_code == 200
    assert Decimal(upd.json()["pricing"]["subtotal_inr"]) == Decimal("343.00") * 2 + Decimal("286.00") * 2

    # Replace D0004 with D0005 (Idli Sambar, jain_friendly=true, ₹286)
    rep = client.put(
        "/api/v1/cart/items/D0004/replace",
        json={"new_dish_id": "D0005", "quantity": 1},
        headers=headers,
    )
    assert rep.status_code == 200
    dish_ids = {i["dish_id"] for i in rep.json()["items"]}
    assert dish_ids == {"D0003", "D0005"}

    # Remove D0003
    rem = client.delete("/api/v1/cart/items/D0003", headers=headers)
    assert rem.status_code == 200
    assert {i["dish_id"] for i in rem.json()["items"]} == {"D0005"}

    # Clear cart
    clr = client.delete("/api/v1/cart", headers=headers)
    assert clr.status_code == 200
    assert clr.json()["item_count"] == 0
    assert clr.json()["restaurant_id"] is None


def test_single_restaurant_enforcement_and_explicit_replace(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    _, headers, _ = _eval_user(client, created_user_ids, diet="nonveg", allergens=[])

    r1 = client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    assert r1.status_code == 201
    assert r1.json()["restaurant_id"] == "R001"

    # D0026 belongs to R002 -> conflict unless replace_cart=true
    conflict = client.post(
        "/api/v1/cart/items", json={"dish_id": "D0026", "quantity": 1}, headers=headers
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "RESTAURANT_CONFLICT"

    replaced = client.post(
        "/api/v1/cart/items",
        json={"dish_id": "D0026", "quantity": 1, "replace_cart": True},
        headers=headers,
    )
    assert replaced.status_code == 201
    assert replaced.json()["restaurant_id"] == "R002"
    assert [i["dish_id"] for i in replaced.json()["items"]] == ["D0026"]


def test_hard_blocks_closed_diet_allergen_invalid_qty_and_dish(
    client: TestClient, db_session: Session, created_user_ids: list[uuid.UUID]
) -> None:
    # Closed restaurant R013 dish
    closed_dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == "R013").limit(1))
    assert closed_dish is not None

    # Allergen dish (D0003 has gluten + tree_nut)
    _, veg_gluten_hdrs, _ = _eval_user(
        client, created_user_ids, diet="veg", allergens=["gluten"]
    )
    # Closed restaurant blocked
    c_resp = client.post(
        "/api/v1/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=veg_gluten_hdrs
    )
    assert c_resp.status_code == 409
    assert c_resp.json()["detail"]["code"] == "RESTAURANT_CLOSED"

    # Allergen conflict blocked
    a_resp = client.post(
        "/api/v1/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=veg_gluten_hdrs
    )
    assert a_resp.status_code == 400
    assert a_resp.json()["detail"]["code"] == "ALLERGEN_CONFLICT"

    # Diet violation blocked (D0002 is Chettinad Chicken nonveg)
    d_resp = client.post(
        "/api/v1/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=veg_gluten_hdrs
    )
    assert d_resp.status_code == 400
    assert d_resp.json()["detail"]["code"] == "DIET_VIOLATION"

    # Invalid dish ID
    nf = client.post(
        "/api/v1/cart/items", json={"dish_id": "D9999", "quantity": 1}, headers=veg_gluten_hdrs
    )
    assert nf.status_code == 404

    # Invalid quantities
    assert (
        client.post(
            "/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 0}, headers=veg_gluten_hdrs
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cart/items", json={"dish_id": "D0001", "quantity": -2}, headers=veg_gluten_hdrs
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 51}, headers=veg_gluten_hdrs
        ).status_code
        == 422
    )


def test_budget_enforcement_and_persisted_request_constraint(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    # Profile default budget ₹400
    _, headers, _ = _eval_user(client, created_user_ids, diet="veg", budget=400)

    # D0001 is ₹343 -> allowed
    ok = client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    assert ok.status_code == 201

    # Adding 2nd D0001 -> ₹686 > ₹400 -> blocked
    over = client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    assert over.status_code == 400
    assert over.json()["detail"]["code"] == "BUDGET_EXCEEDED"

    # Persisted tighter request-level max_budget_inr survives subsequent calls
    _, hdrs2, _ = _eval_user(client, created_user_ids, diet="veg")
    first = client.post(
        "/api/v1/cart/items",
        json={"dish_id": "D0005", "quantity": 1, "max_budget_inr": 350},
        headers=hdrs2,
    )
    assert first.status_code == 201
    assert first.json()["effective_budget_inr"] == 350

    second = client.post(
        "/api/v1/cart/items",
        json={"dish_id": "D0005", "quantity": 1},
        headers=hdrs2,
    )
    assert second.status_code == 400
    assert second.json()["detail"]["code"] == "BUDGET_EXCEEDED"


def test_preview_invalidation_expiry_reuse_and_cross_user_isolation(
    client: TestClient, db_session: Session, created_user_ids: list[uuid.UUID]
) -> None:
    _, hdrs_a, _ = _eval_user(client, created_user_ids, diet="veg")
    _, hdrs_b, _ = _eval_user(client, created_user_ids, diet="veg")

    client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=hdrs_a)
    preview = client.post("/api/v1/orders/preview", headers=hdrs_a)
    assert preview.status_code == 200, preview.text
    conf_id = preview.json()["confirmation_id"]
    assert preview.json()["requires_high_value_reconfirm"] is False
    assert preview.json()["expires_in_seconds"] == 300

    # Preview must NOT place an order
    assert client.get("/api/v1/orders", headers=hdrs_a).json()["total"] == 0

    # Cross-user cannot consume User A's confirmation token
    cross = client.post("/api/v1/orders", json={"confirmation_id": conf_id}, headers=hdrs_b)
    assert cross.status_code == 404

    # Missing / invalid confirmation rejected
    assert client.post("/api/v1/orders", json={"confirmation_id": "x" * 24}, headers=hdrs_a).status_code == 404
    assert client.post("/api/v1/orders", json={}, headers=hdrs_a).status_code == 422

    # Cart modification invalidates confirmation
    client.patch("/api/v1/cart/items/D0001", json={"quantity": 2}, headers=hdrs_a)
    invalidated = client.post("/api/v1/orders", json={"confirmation_id": conf_id}, headers=hdrs_a)
    assert invalidated.status_code == 409
    assert invalidated.json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"

    # Profile change invalidates confirmation
    p2 = client.post("/api/v1/orders/preview", headers=hdrs_a)
    assert p2.status_code == 200
    conf2 = p2.json()["confirmation_id"]
    client.put("/api/v1/profile", json={"address": "99 Updated Street, Bengaluru"}, headers=hdrs_a)
    inv_prof = client.post("/api/v1/orders", json={"confirmation_id": conf2}, headers=hdrs_a)
    assert inv_prof.status_code == 409
    assert inv_prof.json()["detail"]["code"] == "CONFIRMATION_INVALIDATED"

    # Expired confirmation rejected (410 Gone)
    p3 = client.post("/api/v1/orders/preview", headers=hdrs_a)
    conf3 = p3.json()["confirmation_id"]
    row = db_session.scalar(
        select(OrderConfirmation).where(OrderConfirmation.token_hash == hash_token(conf3))
    )
    assert row is not None
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    db_session.commit()
    exp_resp = client.post("/api/v1/orders", json={"confirmation_id": conf3}, headers=hdrs_a)
    assert exp_resp.status_code == 410
    assert exp_resp.json()["detail"]["code"] == "CONFIRMATION_EXPIRED"

    # Valid placement succeeds and clears cart; reuse fails (409)
    p4 = client.post("/api/v1/orders/preview", headers=hdrs_a)
    conf4 = p4.json()["confirmation_id"]
    placed = client.post("/api/v1/orders", json={"confirmation_id": conf4}, headers=hdrs_a)
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"
    assert client.get("/api/v1/cart", headers=hdrs_a).json()["item_count"] == 0

    reused = client.post("/api/v1/orders", json={"confirmation_id": conf4}, headers=hdrs_a)
    assert reused.status_code == 409
    assert reused.json()["detail"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Cross-user tracking & cancellation blocked (404)
    assert client.get(f"/api/v1/orders/{order_id}", headers=hdrs_b).status_code == 404
    assert client.post(f"/api/v1/orders/{order_id}/cancel", headers=hdrs_b).status_code == 404


def test_high_value_two_stage_approval_and_placement(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    """Orders > ₹2,000 require a separate server-side approval stage issuing a distinct token."""
    _, headers, _ = _eval_user(client, created_user_ids, diet="veg")

    # 7 x D0001 (₹343) = ₹2,401 (> ₹2,000)
    add = client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 7}, headers=headers)
    assert add.status_code == 201

    preview = client.post("/api/v1/orders/preview", headers=headers)
    assert preview.status_code == 200
    body = preview.json()
    assert Decimal(body["pricing"]["total_inr"]) == Decimal("2401.00")
    assert body["requires_high_value_reconfirm"] is True
    assert body["confirmation_state"] == "AWAITING_HIGH_VALUE_APPROVAL"
    conf_id = body["confirmation_id"]

    # Direct placement without separate approval MUST fail
    direct = client.post("/api/v1/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert direct.status_code == 409
    assert direct.json()["detail"]["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    # Approval with mismatched total MUST fail
    mismatch = client.post(
        f"/api/v1/orders/confirmations/{conf_id}/approve-high-value",
        json={"expected_total_inr": "1000.00"},
        headers=headers,
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"]["code"] == "TOTAL_MISMATCH"

    # Valid second approval stage
    approved = client.post(
        f"/api/v1/orders/confirmations/{conf_id}/approve-high-value",
        json={"expected_total_inr": "2401.00"},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    approval_id = approved.json()["high_value_approval_id"]
    assert approved.json()["confirmation_state"] == "HIGH_VALUE_APPROVED"

    # Placement without/wrong approval receipt MUST fail
    bad_receipt = client.post(
        "/api/v1/orders",
        json={"confirmation_id": conf_id, "high_value_approval_id": "wrong-token"},
        headers=headers,
    )
    assert bad_receipt.status_code == 409
    assert bad_receipt.json()["detail"]["code"] == "INVALID_HIGH_VALUE_APPROVAL"

    # Placement with both valid tokens succeeds
    placed = client.post(
        "/api/v1/orders",
        json={"confirmation_id": conf_id, "high_value_approval_id": approval_id},
        headers=headers,
    )
    assert placed.status_code == 201, placed.text
    assert placed.json()["high_value_reconfirmed"] is True
    assert Decimal(placed.json()["total_inr"]) == Decimal("2401.00")


def test_concurrent_duplicate_order_placement_creates_exactly_one_order(
    client: TestClient, db_session: Session, created_user_ids: list[uuid.UUID]
) -> None:
    """Two simultaneous place_order calls with the same confirmation_id produce exactly 1 order."""
    _, headers, uid = _eval_user(client, created_user_ids, diet="veg")
    client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    conf_id = client.post("/api/v1/orders/preview", headers=headers).json()["confirmation_id"]

    def _attempt_place(_: int) -> int:
        with SessionLocal() as thread_db:
            user = thread_db.get(User, uid)
            assert user is not None
            _ = user.profile
            try:
                commerce_svc.place_order(thread_db, user, conf_id)
                return 201
            except Exception as exc:
                return getattr(exc, "status_code", 500)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(_attempt_place, [1, 2]))

    assert results == [201, 409]
    count = len(db_session.scalars(select(Order).where(Order.user_id == uid)).all())
    assert count == 1


def test_order_lifecycle_states_and_cancellation_rules(
    client: TestClient, db_session: Session, created_user_ids: list[uuid.UUID]
) -> None:
    _, headers, _ = _eval_user(client, created_user_ids, diet="veg")

    # Place Order 1 and cancel immediately while PLACED
    client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    c1 = client.post("/api/v1/orders/preview", headers=headers).json()["confirmation_id"]
    o1 = client.post("/api/v1/orders", json={"confirmation_id": c1}, headers=headers).json()
    assert o1["status"] == "PLACED"
    assert o1["can_cancel"] is True

    cancelled = client.post(
        f"/api/v1/orders/{o1['id']}/cancel",
        json={"reason": "Changed my mind"},
        headers=headers,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["can_cancel"] is False
    assert cancelled.json()["timeline"]["cancelled_at"] is not None

    # Double-cancel blocked
    assert (
        client.post(f"/api/v1/orders/{o1['id']}/cancel", headers=headers).status_code == 409
    )

    # Place Order 2 and step through PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    c2 = client.post("/api/v1/orders/preview", headers=headers).json()["confirmation_id"]
    o2 = client.post("/api/v1/orders", json={"confirmation_id": c2}, headers=headers).json()
    o2_row = db_session.get(Order, uuid.UUID(o2["id"]))
    assert o2_row is not None

    expected_steps = [
        (20, "ACCEPTED", True),
        (50, "PREPARING", False),
        (100, "OUT_FOR_DELIVERY", False),
        (160, "DELIVERED", False),
    ]
    for elapsed_sec, expected_status, expected_cancellable in expected_steps:
        o2_row.placed_at = datetime.now(timezone.utc) - timedelta(seconds=elapsed_sec)
        db_session.commit()
        tracked = client.get(f"/api/v1/orders/{o2['id']}", headers=headers)
        assert tracked.status_code == 200
        assert tracked.json()["status"] == expected_status
        assert tracked.json()["can_cancel"] is expected_cancellable
        if not expected_cancellable:
            # Cancellation must fail once PREPARING or later
            bad_cancel = client.post(f"/api/v1/orders/{o2['id']}/cancel", headers=headers)
            assert bad_cancel.status_code == 409
