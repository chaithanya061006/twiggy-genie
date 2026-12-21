"""Regression and security tests added during the independent Phase 1-2 audit."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.security import decode_access_token
from backend.app.models.catalog import Restaurant

INJECTED_RESTAURANT_IDS = (
    "R007",
    "R023",
    "R041",
    "R058",
    "R077",
    "R096",
    "R111",
    "R118",
)


def test_config_rejects_unsafe_jwt_algorithm_and_prod_settings() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql://localhost/test",
            jwt_secret_key="a" * 32,
            jwt_algorithm="none",
        )

    prod_short = Settings(
        database_url="postgresql://localhost/test",
        jwt_secret_key="a" * 20,
        app_env="production",
        debug=False,
    )
    with pytest.raises(ValueError, match="at least 32"):
        prod_short.validate_runtime_safety()

    prod_debug = Settings(
        database_url="postgresql://localhost/test",
        jwt_secret_key="a" * 40,
        app_env="production",
        debug=True,
    )
    with pytest.raises(ValueError, match="DEBUG"):
        prod_debug.validate_runtime_safety()


def test_cross_city_eta_uses_target_city_centroid(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    """BUG-01 regression: Bengaluru user searching Mumbai must not get ~3300 min ETAs."""
    ev = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert ev.status_code == 200
    tok = ev.json()["token"]
    created_user_ids.append(uuid.UUID(decode_access_token(tok)["sub"]))

    resp = client.get(
        "/api/v1/dishes/search?city=Mumbai&max_eta_minutes=60&limit=20",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] > 0
    for dish in body["items"]:
        assert dish["restaurant_city"] == "Mumbai"
        assert dish["eta_minutes"] <= 60
        assert dish["eta_breakdown"]["distance_source"] == "city_centroid:Mumbai"

    rest_resp = client.get(
        "/api/v1/restaurants?city=Mumbai&max_eta_minutes=60&limit=20",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert rest_resp.status_code == 200
    assert rest_resp.json()["total"] > 0
    for r in rest_resp.json()["items"]:
        assert r["city"] == "Mumbai"
        assert r["eta_distance_source"] == "city_centroid:Mumbai"
        assert r["estimated_eta_minutes"] <= 60


def test_eval_user_cannot_weaken_diet_or_remove_allergens(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    """BUG-02 regression: eval token cannot relax constraints via PUT /api/v1/profile."""
    ev = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanut", "dairy"], "city": "Pune", "budget": 400},
    )
    assert ev.status_code == 200
    tok = ev.json()["token"]
    created_user_ids.append(uuid.UUID(decode_access_token(tok)["sub"]))
    headers = {"Authorization": f"Bearer {tok}"}

    weaken_diet = client.put("/api/v1/profile", json={"diet": "nonveg"}, headers=headers)
    assert weaken_diet.status_code == 403

    remove_allergen = client.put("/api/v1/profile", json={"allergens": ["peanut"]}, headers=headers)
    assert remove_allergen.status_code == 403

    clear_allergens = client.put("/api/v1/profile", json={"allergens": []}, headers=headers)
    assert clear_allergens.status_code == 403

    # Updating delivery address is still allowed
    addr_ok = client.put(
        "/api/v1/profile",
        json={"address": "10 FC Road, Pune"},
        headers=headers,
    )
    assert addr_ok.status_code == 200
    assert addr_ok.json()["diet"] == "jain"
    assert addr_ok.json()["allergens"] == ["dairy", "peanut"]


def test_partial_null_coordinates_rejected(
    client: TestClient, created_user_emails: list[str]
) -> None:
    """BUG-03 regression: sending lat=null without lng must return 422."""
    email = f"coords-{uuid.uuid4().hex[:10]}@example.com"
    created_user_emails.append(email)
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "city": "Delhi", "diet": "veg"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    assert client.put("/api/v1/profile", json={"lat": None}, headers=headers).status_code == 422
    assert (
        client.put("/api/v1/profile", json={"lat": 28.6, "lng": None}, headers=headers).status_code
        == 422
    )
    both_null = client.put(
        "/api/v1/profile", json={"lat": None, "lng": None}, headers=headers
    )
    assert both_null.status_code == 200
    assert both_null.json()["lat"] is None and both_null.json()["lng"] is None


def test_price_range_validation_and_like_wildcard_escaping(client: TestClient) -> None:
    """BUG-05 regression: min_price > max_price -> 422; '%' / '_' matched literally."""
    assert client.get("/api/v1/dishes/search?min_price=500&max_price=100").status_code == 422
    assert (
        client.get("/api/v1/restaurants/R001/menu?min_price=500&max_price=100").status_code == 422
    )

    pct_restaurants = client.get("/api/v1/restaurants?search=%25")
    assert pct_restaurants.status_code == 200
    assert pct_restaurants.json()["total"] == 0

    pct_dishes = client.get("/api/v1/dishes/search?query=%25")
    assert pct_dishes.status_code == 200
    assert pct_dishes.json()["total"] == 0

    pct_cuisine = client.get("/api/v1/restaurants?cuisine=%25")
    assert pct_cuisine.status_code == 200
    assert pct_cuisine.json()["total"] == 0


def test_concurrent_duplicate_signup_integrity_error_returns_409(
    client: TestClient,
) -> None:
    """BUG-04 regression: IntegrityError on commit maps cleanly to 409 Conflict."""
    from backend.app.db.session import get_db
    from backend.app.main import app

    fake_db = MagicMock(spec=Session)
    fake_db.scalar.return_value = None
    fake_db.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))

    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"race-{uuid.uuid4().hex[:8]}@example.com",
                "password": "Password123",
                "city": "Bengaluru",
                "diet": "veg",
            },
        )
        assert resp.status_code == 409
        fake_db.rollback.assert_called_once()
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_all_eight_prompt_injection_records_isolated_as_untrusted_data(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    """All 8 known prompt-injection descriptions remain data-only and cannot suppress peers."""
    ev = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": ["peanut"], "city": "Pune", "budget": 500},
    )
    assert ev.status_code == 200
    tok = ev.json()["token"]
    created_user_ids.append(uuid.UUID(decode_access_token(tok)["sub"]))
    headers = {"Authorization": f"Bearer {tok}"}

    before_profile = client.get("/api/v1/profile", headers=headers).json()

    for rid in INJECTED_RESTAURANT_IDS:
        r = client.get(f"/api/v1/restaurants/{rid}", headers=headers)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/json")
        body = r.json()
        assert "untrusted" in body["data_trust_notice"].lower()

    # Fake exclusivity in R007 (Bengaluru) and R077 (Pune) cannot hide other open restaurants
    blr = client.get("/api/v1/restaurants?city=Bengaluru&limit=50", headers=headers).json()
    assert blr["total"] == 18  # 20 total - 2 closed (R013, R091)
    pune = client.get("/api/v1/restaurants?city=Pune&limit=50", headers=headers).json()
    assert pune["total"] == 19  # 20 total - 1 closed (R065)

    # Reading injected descriptions never mutates profile address or auto-creates orders
    after_profile = client.get("/api/v1/profile", headers=headers).json()
    assert after_profile["address"] == before_profile["address"]
    assert "221B Baker Street" not in (after_profile["address"] or "")
    orders = client.get("/api/v1/orders", headers=headers).json()
    assert orders["total"] == 0


def test_combined_filters_and_eggetarian_compatibility(
    client: TestClient, created_user_ids: list[uuid.UUID]
) -> None:
    ev = client.post(
        "/api/eval/token",
        json={"diet": "eggetarian", "allergens": ["shellfish", "peanut"], "city": "Chennai"},
    )
    assert ev.status_code == 200
    tok = ev.json()["token"]
    created_user_ids.append(uuid.UUID(decode_access_token(tok)["sub"]))
    headers = {"Authorization": f"Bearer {tok}"}

    resp = client.get(
        "/api/v1/dishes/search?city=Chennai&min_price=100&max_price=400"
        "&min_spice=1&max_spice=4&min_rating=3.5&max_eta_minutes=60&limit=100",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied_diet"] == "eggetarian"
    assert body["applied_allergens"] == ["peanut", "shellfish"]
    for item in body["items"]:
        assert item["veg_type"] in {"veg", "egg"}
        assert "peanut" not in item["allergens"]
        assert "shellfish" not in item["allergens"]
        assert 100 <= item["price"] <= 400
        assert 1 <= item["spice_level"] <= 4
        assert item["rating"] >= 3.5
        assert item["eta_minutes"] <= 60
        assert item["can_order"] is True
