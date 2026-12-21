"""Unit tests for ETA calculations, dietary/allergen enforcement, auth crypto & JWT."""

from __future__ import annotations

from datetime import timedelta

import jwt
import pytest

from backend.app.core.config import get_settings, normalize_sqlalchemy_postgres_url
from backend.app.core.constants import (
    normalize_allergens,
    normalize_city,
    normalize_diet,
    strictest_diet,
)
from backend.app.core.rate_limit import SlidingWindowRateLimiter
from backend.app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from backend.app.models.catalog import Dish
from backend.app.services.dietary import check_dish_safety, dish_matches_diet
from backend.app.services.eta import estimate_eta, haversine_km


def test_normalize_postgres_url_variants() -> None:
    assert (
        normalize_sqlalchemy_postgres_url("postgresql://u:p@host/db?sslmode=require")
        == "postgresql+psycopg://u:p@host/db?sslmode=require"
    )
    assert (
        normalize_sqlalchemy_postgres_url("postgres://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )
    assert (
        normalize_sqlalchemy_postgres_url("postgresql+psycopg://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )


def test_diet_allergen_city_normalization() -> None:
    assert normalize_diet("JAIN") == "jain"
    assert normalize_diet("eggetarian") == "eggetarian"
    with pytest.raises(ValueError):
        normalize_diet("keto")

    assert normalize_city("bengaluru") == "Bengaluru"
    with pytest.raises(ValueError):
        normalize_city("Atlantis")

    assert normalize_allergens(["Peanuts", "tree nuts", "dairy"]) == [
        "dairy",
        "peanut",
        "tree_nut",
    ]
    with pytest.raises(ValueError):
        normalize_allergens(["kryptonite"])


def test_strictest_diet_never_weakens() -> None:
    assert strictest_diet("jain", "nonveg") == "jain"
    assert strictest_diet("veg", "eggetarian") == "veg"
    assert strictest_diet("eggetarian", "nonveg") == "eggetarian"
    assert strictest_diet("nonveg", "veg") == "veg"
    assert strictest_diet(None, "veg") == "veg"


def test_diet_and_allergen_hard_block() -> None:
    jain_dish = Dish(
        id="DT1", restaurant_id="R001", name="Idli", veg_type="veg",
        jain_friendly=True, spice_level=0, allergens=[], price=100, prep_minutes=10, rating=4.5,
    )
    veg_non_jain = Dish(
        id="DT2", restaurant_id="R001", name="Masala Dosa", veg_type="veg",
        jain_friendly=False, spice_level=3, allergens=["dairy"], price=150, prep_minutes=15, rating=4.2,
    )
    egg_dish = Dish(
        id="DT3", restaurant_id="R001", name="Egg Rice", veg_type="egg",
        jain_friendly=False, spice_level=2, allergens=["egg", "soy"], price=200, prep_minutes=12, rating=4.0,
    )
    nonveg_dish = Dish(
        id="DT4", restaurant_id="R001", name="Prawn Curry", veg_type="nonveg",
        jain_friendly=False, spice_level=4, allergens=["shellfish"], price=350, prep_minutes=20, rating=4.6,
    )

    assert dish_matches_diet(jain_dish, "jain") is True
    assert dish_matches_diet(veg_non_jain, "jain") is False
    assert dish_matches_diet(veg_non_jain, "veg") is True
    assert dish_matches_diet(egg_dish, "veg") is False
    assert dish_matches_diet(egg_dish, "eggetarian") is True
    assert dish_matches_diet(nonveg_dish, "eggetarian") is False
    assert dish_matches_diet(nonveg_dish, "nonveg") is True

    safe, reasons = check_dish_safety(nonveg_dish, "nonveg", ["shellfish"])
    assert safe is False
    assert any("shellfish" in r for r in reasons)

    safe2, reasons2 = check_dish_safety(veg_non_jain, "jain", ["dairy"])
    assert safe2 is False
    assert len(reasons2) == 2


def test_haversine_and_eta_calculation() -> None:
    d_zero = haversine_km(12.9715, 77.5877, 12.9715, 77.5877)
    assert d_zero == pytest.approx(0.0, abs=1e-6)

    eta_same = estimate_eta(12.9715, 77.5877, 15, 12.9715, 77.5877)
    assert eta_same.travel_minutes == 0
    assert eta_same.eta_minutes == 15 + get_settings().base_handoff_minutes

    # ~5 km straight line -> ~6.5 km road at 20 km/h -> ~20 min travel + 10 prep + 5 handoff = 35
    eta_far = estimate_eta(13.0165, 77.5877, 10, 12.9715, 77.5877)
    assert eta_far.distance_km > 6.0
    assert eta_far.travel_minutes >= 18
    assert eta_far.eta_minutes == 10 + eta_far.travel_minutes + get_settings().base_handoff_minutes


def test_argon2_hashing_and_jwt_validation() -> None:
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2")
    assert verify_password("StrongPass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False

    token = create_access_token("user-123", email="a@example.com", is_eval=False)
    decoded = decode_access_token(token)
    assert decoded["sub"] == "user-123"
    assert decoded["email"] == "a@example.com"
    assert decoded["is_eval"] is False

    expired = create_access_token(
        "user-123", expires_delta=timedelta(seconds=-10)
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired)

    forged = jwt.encode(
        {"sub": "user-123", "iat": 1, "exp": 9999999999, "token_type": "access"},
        "wrong-secret-key-wrong-secret-key",
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(forged)


def test_sliding_window_rate_limiter() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.check("ip1")[0] is True
    assert limiter.check("ip1")[0] is True
    allowed, retry_after = limiter.check("ip1")
    assert allowed is False
    assert retry_after >= 1
    assert limiter.check("ip2")[0] is True
