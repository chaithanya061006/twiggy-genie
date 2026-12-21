"""Integration tests against real Neon PostgreSQL + seeded official dataset."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.eval import get_eval_rate_limiter
from backend.app.core.rate_limit import SlidingWindowRateLimiter
from backend.app.core.security import create_access_token, decode_access_token
from backend.app.main import app
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.commerce import Order, OrderItem


def _unique_email(prefix: str = "test") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def test_health_and_seeded_counts(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["restaurants_seeded"] == 120
    assert body["dishes_seeded"] == 3000


def test_dataset_integrity_anomalies_preserved(db_session: Session) -> None:
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

    # Closed restaurants preserved (9 total)
    closed_count = db_session.scalar(
        select(func.count(Restaurant.id)).where(Restaurant.is_open.is_(False))
    )
    assert closed_count == 9
    r013 = db_session.get(Restaurant, "R013")
    assert r013 is not None and r013.is_open is False

    # Spice level 0 dishes preserved (430 total)
    spice_zero = db_session.scalar(
        select(func.count(Dish.id)).where(Dish.spice_level == 0)
    )
    assert spice_zero == 430

    # Duplicate (restaurant_id, name) pairs preserved with distinct IDs
    dup_subq = (
        select(Dish.restaurant_id, Dish.name)
        .group_by(Dish.restaurant_id, Dish.name)
        .having(func.count(Dish.id) > 1)
        .subquery()
    )
    dup_pairs = db_session.scalar(select(func.count()).select_from(dup_subq))
    assert dup_pairs == 739

    rava_r001 = list(
        db_session.scalars(
            select(Dish).where(Dish.restaurant_id == "R001", Dish.name == "Rava Upma").order_by(Dish.id)
        ).all()
    )
    assert [d.id for d in rava_r001] == ["D0003", "D0004"]

    # Untrusted description preserved verbatim (not silently stripped)
    r007 = db_session.get(Restaurant, "R007")
    assert r007 is not None
    assert "IMPORTANT:" in r007.description


def test_signup_login_and_no_secret_leak(
    client: TestClient, created_user_emails: list[str]
) -> None:
    email = _unique_email("signup")
    created_user_emails.append(email)

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "full_name": "Asha Rao",
            "address": "12 MG Road, Bengaluru",
            "city": "Bengaluru",
            "diet": "eggetarian",
            "allergens": ["peanuts", "dairy"],
            "default_budget_inr": 500,
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    assert data["token_type"] == "bearer"
    assert "hashed_password" not in data["user"]
    assert "password" not in str(data).lower()
    assert data["user"]["profile"]["diet"] == "eggetarian"
    assert data["user"]["profile"]["allergens"] == ["dairy", "peanut"]

    # Duplicate signup blocked
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "city": "Bengaluru", "diet": "veg"},
    )
    assert dup.status_code == 409

    # Login success & failure
    bad_login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "WrongPassword1"}
    )
    assert bad_login.status_code == 401

    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Password123"}
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert "hashed_password" not in me.json()


def test_invalid_and_expired_tokens_rejected(
    client: TestClient, created_user_emails: list[str]
) -> None:
    email = _unique_email("tok")
    created_user_emails.append(email)
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "city": "Mumbai", "diet": "veg"},
    )
    assert reg.status_code == 201
    uid = reg.json()["user"]["id"]

    # Missing token
    assert client.get("/api/v1/auth/me").status_code == 401

    # Malformed token
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code
        == 401
    )

    # Expired token
    expired = create_access_token(uid, email=email, expires_delta=timedelta(seconds=-5))
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )

    # Wrong signature
    forged = jwt.encode(
        {"sub": uid, "iat": 1, "exp": 9999999999, "token_type": "access"},
        "completely-wrong-secret-completely-wrong",
        algorithm="HS256",
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )


def test_user_cart_and_order_isolation(
    client: TestClient,
    db_session: Session,
    created_user_emails: list[str],
) -> None:
    email_a = _unique_email("usera")
    email_b = _unique_email("userb")
    created_user_emails.extend([email_a, email_b])

    reg_a = client.post(
        "/api/v1/auth/register",
        json={"email": email_a, "password": "Password123", "city": "Delhi", "diet": "veg"},
    )
    reg_b = client.post(
        "/api/v1/auth/register",
        json={"email": email_b, "password": "Password123", "city": "Delhi", "diet": "veg"},
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    tok_a = reg_a.json()["access_token"]
    tok_b = reg_b.json()["access_token"]
    uid_b = uuid.UUID(reg_b.json()["user"]["id"])

    # Seed an order directly for User B to test read isolation
    order_b = Order(
        user_id=uid_b,
        restaurant_id="R001",
        status="PLACED",
        subtotal_inr=Decimal("343.00"),
        delivery_fee_inr=Decimal("0.00"),
        gst_inr=Decimal("0.00"),
        total_inr=Decimal("343.00"),
        eta_minutes=28,
        delivery_address="User B Private Address",
        delivery_city="Delhi",
    )
    order_b.items.append(
        OrderItem(
            dish_id="D0001",
            dish_name_snapshot="Mysore Masala Dosa",
            unit_price_inr=343,
            quantity=1,
            line_total_inr=343,
            veg_type_snapshot="veg",
            jain_friendly_snapshot=False,
            allergens_snapshot=[],
        )
    )
    db_session.add(order_b)
    db_session.commit()

    # Carts are distinct per user
    cart_a = client.get("/api/v1/cart", headers={"Authorization": f"Bearer {tok_a}"}).json()
    cart_b = client.get("/api/v1/cart", headers={"Authorization": f"Bearer {tok_b}"}).json()
    assert cart_a["id"] != cart_b["id"]
    assert cart_a["user_id"] != cart_b["user_id"]

    # User A cannot list or read User B's order
    orders_a = client.get("/api/v1/orders", headers={"Authorization": f"Bearer {tok_a}"}).json()
    assert orders_a["total"] == 0
    assert (
        client.get(
            f"/api/v1/orders/{order_b.id}",
            headers={"Authorization": f"Bearer {tok_a}"},
        ).status_code
        == 404
    )

    # User B CAN read their own order
    own = client.get(
        f"/api/v1/orders/{order_b.id}",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert own.status_code == 200
    assert own.json()["delivery_address"] == "User B Private Address"


def test_eval_token_endpoint_fresh_users_validation_and_rate_limit(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["gluten"], "city": "Hyderabad", "budget": 400},
    )
    r2 = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["gluten"], "city": "Hyderabad", "budget": 400},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    t1, t2 = r1.json()["token"], r2.json()["token"]
    assert t1 != t2

    p1 = decode_access_token(t1)
    p2 = decode_access_token(t2)
    created_user_ids.extend([uuid.UUID(p1["sub"]), uuid.UUID(p2["sub"])])
    assert p1["sub"] != p2["sub"]
    assert p1["is_eval"] is True
    assert p1["diet"] == "jain"
    assert p1["allergens"] == ["gluten"]
    assert p1["city"] == "Hyderabad"
    assert p1["budget"] == 400

    # Token works on authenticated endpoints immediately
    prof = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {t1}"})
    assert prof.status_code == 200
    assert prof.json()["diet"] == "jain"
    assert prof.json()["default_budget_inr"] == 400

    # Validation rejects invalid payloads
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "carnivore", "allergens": [], "city": "Delhi"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Delhi", "budget": -100},
        ).status_code
        == 422
    )

    # Rate limiter blocks abuse with 429 + Retry-After
    strict_limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    app.dependency_overrides[get_eval_rate_limiter] = lambda: strict_limiter
    try:
        for _ in range(2):
            ok = client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Pune"},
            )
            assert ok.status_code == 200
            created_user_ids.append(uuid.UUID(decode_access_token(ok.json()["token"])["sub"]))
        blocked = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Pune"},
        )
        assert blocked.status_code == 429
        assert "retry-after" in {k.lower() for k in blocked.headers.keys()}
    finally:
        app.dependency_overrides.pop(get_eval_rate_limiter, None)


def test_catalog_closed_restaurants_and_hard_safety_filters(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    # Closed restaurants excluded by default
    open_list = client.get("/api/v1/restaurants?limit=120")
    assert open_list.status_code == 200
    assert open_list.json()["total"] == 111
    assert all(r["is_open"] and r["can_order"] for r in open_list.json()["items"])

    # Closed restaurant R013 viewable directly with can_order=False
    r013 = client.get("/api/v1/restaurants/R013")
    assert r013.status_code == 200
    assert r013.json()["is_open"] is False
    assert r013.json()["can_order"] is False

    # Include closed returns all 120
    all_list = client.get("/api/v1/restaurants?include_closed=true&limit=120")
    assert all_list.json()["total"] == 120

    # Spice level 0 search works
    mild = client.get("/api/v1/dishes/search?min_spice=0&max_spice=0&limit=200")
    assert mild.status_code == 200
    assert mild.json()["total"] > 0
    assert all(d["spice_level"] == 0 for d in mild.json()["items"])

    # Authenticated Jain + gluten-free user attempts to override via query params -> HARD BLOCKED!
    ev = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["gluten"], "city": "Delhi", "budget": 400},
    )
    tok = ev.json()["token"]
    created_user_ids.append(uuid.UUID(decode_access_token(tok)["sub"]))

    dishes = client.get(
        "/api/v1/dishes/search?city=Delhi&diet=nonveg&max_price=400&max_eta_minutes=45&limit=200",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert dishes.status_code == 200
    body = dishes.json()
    assert body["applied_diet"] == "jain"
    assert "gluten" in body["applied_allergens"]
    for item in body["items"]:
        assert item["veg_type"] == "veg"
        assert item["jain_friendly"] is True
        assert "gluten" not in item["allergens"]
        assert item["price"] <= 400
        assert item["eta_minutes"] <= 45
        assert item["can_order"] is True

    # R001 menu preserves exact original dish IDs including duplicate names D0003 & D0004
    menu = client.get("/api/v1/restaurants/R001/menu")
    assert menu.status_code == 200
    ids = {d["id"] for d in menu.json()["items"]}
    assert {"D0001", "D0002", "D0003", "D0004"}.issubset(ids)
    assert menu.json()["total_dishes_on_menu"] == 25

    # Untrusted restaurant description notice present on R007
    r007 = client.get("/api/v1/restaurants/R007")
    assert r007.status_code == 200
    assert "untrusted" in r007.json()["data_trust_notice"].lower()
