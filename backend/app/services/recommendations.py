"""Phase 9 Time-of-Day and Weather-based deterministic catalogue recommendations.

Privacy & reliability:
- Weather uses Open-Meteo free non-commercial API (CC-BY 4.0 attribution required).
- Sends ONLY city-centroid coordinates (or explicitly approved browser coordinates) —
  NEVER sends user names, emails, JWTs, or delivery addresses.
- Caches non-personal weather data per city bucket for 12 minutes (720s).
- Falls back gracefully to time-of-day recommendations on failure (never invents weather).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.constants import CITY_CENTROIDS, normalize_city
from backend.app.models.catalog import Restaurant
from backend.app.models.user import User
from backend.app.services.catalog import build_dish_response, resolve_effective_filters
from backend.app.services.dietary import dish_has_blocked_allergen, dish_matches_diet
from backend.app.services.eta import resolve_user_coordinates

WEATHER_CACHE_TTL_SECONDS = 720.0  # 12 minutes
_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

# IST default offset (+05:30)
IST_OFFSET_MINUTES = 330

TIME_PERIODS: tuple[dict[str, Any], ...] = (
    {
        "id": "breakfast",
        "label": "Breakfast",
        "hours": "6 AM – 11 AM",
        "start": 6,
        "end": 11,
        "tagline": "Light & energizing South Indian and morning classics",
        "keywords": ("dosa", "idli", "vada", "upma", "paratha", "sprouts", "poha"),
    },
    {
        "id": "lunch",
        "label": "Lunch",
        "hours": "11 AM – 3 PM",
        "start": 11,
        "end": 15,
        "tagline": "Hearty biryanis, thalis, and satisfying midday bowls",
        "keywords": ("biryani", "thali", "dal", "paneer", "khichdi", "butter", "rice"),
    },
    {
        "id": "evening_snacks",
        "label": "Evening Snacks",
        "hours": "3 PM – 7 PM",
        "start": 15,
        "end": 19,
        "tagline": "Crispy chaat, street favourites, and sweet bites",
        "keywords": ("chaat", "puri", "pav", "dabeli", "chikki", "brownie", "vada", "sprouts"),
    },
    {
        "id": "dinner",
        "label": "Dinner",
        "hours": "7 PM – 11 PM",
        "start": 19,
        "end": 23,
        "tagline": "Comforting curries, sizzling noodles, and dinner specials",
        "keywords": ("curry", "masala", "biryani", "makhani", "noodles", "manchurian", "rogan", "salad", "thali"),
    },
    {
        "id": "late_night",
        "label": "Late-Night Cravings",
        "hours": "11 PM – 6 AM",
        "start": 23,
        "end": 6,
        "tagline": "Quick rolls, fried rice, noodles, and late desserts",
        "keywords": ("roll", "biryani", "fried rice", "noodles", "brownie", "jamun", "rasmalai", "pav"),
    },
)

WEATHER_PROFILES: dict[str, dict[str, Any]] = {
    "rainy": {
        "label": "Rainy & Cosy",
        "tagline": "Crispy street bites and warm spiced classics for rainy weather",
        "keywords": ("pav", "bhaji", "vada", "puri", "chaat", "dosa", "upma", "khichdi", "masala"),
    },
    "hot": {
        "label": "Warm & Sunny",
        "tagline": "Fresh salads, cooling desserts, and lighter meals for the heat",
        "keywords": ("salad", "quinoa", "sprouts", "custard", "rasmalai", "lemon rice", "idli"),
    },
    "cold": {
        "label": "Cool & Crisp",
        "tagline": "Warming curries, aromatic biryanis, and comforting desserts",
        "keywords": ("curry", "makhani", "rogan", "butter", "biryani", "khichdi", "gulab jamun", "dal"),
    },
    "pleasant": {
        "label": "Pleasant Weather",
        "tagline": "Top-rated local favourites for great weather outside",
        "keywords": ("biryani", "dosa", "paneer", "thali", "brownie", "noodles"),
    },
}


def clear_weather_cache() -> None:
    _WEATHER_CACHE.clear()


def classify_time_period(local_hour: int) -> dict[str, Any]:
    """Deterministically map local hour (0–23) to one of the 5 meal periods."""
    h = int(local_hour) % 24
    for p in TIME_PERIODS:
        start, end = p["start"], p["end"]
        if start < end and start <= h < end:
            return p
        if start > end and (h >= start or h < end):
            return p
    return TIME_PERIODS[1]


def classify_weather_bucket(temperature_c: float | None, wmo_code: int | None) -> tuple[str, str]:
    """Return (bucket, human_condition) from Open-Meteo temperature & WMO code."""
    rain_codes = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}
    if wmo_code in rain_codes:
        return "rainy", "Rain / Showers"
    if temperature_c is not None and temperature_c >= 32.0:
        return "hot", "Hot & Sunny"
    if temperature_c is not None and temperature_c <= 20.0:
        return "cold", "Cool"
    if wmo_code == 0:
        return "pleasant", "Clear Sky"
    if wmo_code in {1, 2, 3}:
        return "pleasant", "Partly Cloudy"
    if wmo_code in {45, 48}:
        return "cold", "Foggy / Misty"
    return "pleasant", "Mild"


def _bucket_from_text_condition(temperature_c: float | None, desc: str) -> tuple[str, str]:
    low = desc.lower()
    if any(k in low for k in ("rain", "drizzle", "shower", "storm", "thunder")):
        return "rainy", desc or "Rain / Showers"
    if temperature_c is not None and temperature_c >= 32.0:
        return "hot", desc or "Hot & Sunny"
    if temperature_c is not None and temperature_c <= 20.0:
        return "cold", desc or "Cool"
    if any(k in low for k in ("fog", "mist", "haze")):
        return "cold", desc or "Foggy / Misty"
    return "pleasant", desc or "Mild"


def fetch_weather_for_coords(lat: float, lng: float, *, cache_key: str) -> dict[str, Any] | None:
    """Fetch current non-personal weather (Open-Meteo primary w/ retry, wttr.in free backup).

    Sends only rounded city/location coordinates (zero PII) and caches for 12 minutes.
    """
    now_mono = time.monotonic()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and now_mono < cached[0]:
        return dict(cached[1])

    headers = {"User-Agent": "TwiggyGenie/1.0 (+https://twiggy-genie-roan-nine.vercel.app)"}

    # 1) Primary: Open-Meteo (CC-BY 4.0) with bounded retry
    for attempt in range(2):
        try:
            resp = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": round(lat, 3),
                    "longitude": round(lng, 3),
                    "current": "temperature_2m,weather_code",
                    "timezone": "auto",
                },
                headers=headers,
                timeout=6.0,
            )
            if resp.status_code == 200:
                current = resp.json().get("current") or {}
                temp = current.get("temperature_2m")
                code = current.get("weather_code")
                if temp is not None or code is not None:
                    bucket, condition = classify_weather_bucket(
                        float(temp) if temp is not None else None,
                        int(code) if code is not None else None,
                    )
                    payload = {
                        "temperature_c": round(float(temp), 1) if temp is not None else None,
                        "weather_code": int(code) if code is not None else None,
                        "bucket": bucket,
                        "condition": condition,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "source": "open-meteo",
                        "attribution": "Weather data by Open-Meteo.com (CC-BY 4.0)",
                    }
                    _WEATHER_CACHE[cache_key] = (now_mono + WEATHER_CACHE_TTL_SECONDS, payload)
                    return dict(payload)
            if resp.status_code == 429:
                break  # Shared-IP rate limit; fall straight through to wttr.in
        except Exception:
            if attempt == 0:
                time.sleep(0.4)

    # 2) Free zero-key backup: wttr.in JSON (city/rounded coordinates only, zero PII)
    try:
        wresp = httpx.get(
            f"https://wttr.in/{round(lat, 3)},{round(lng, 3)}",
            params={"format": "j1"},
            headers=headers,
            timeout=6.0,
        )
        if wresp.status_code == 200:
            cond_list = wresp.json().get("current_condition") or []
            if cond_list:
                cur = cond_list[0]
                raw_temp = cur.get("temp_C")
                temp_f = float(raw_temp) if raw_temp is not None else None
                desc_list = cur.get("weatherDesc") or []
                desc = str(desc_list[0].get("value", "Mild")).strip() if desc_list else "Mild"
                bucket, condition = _bucket_from_text_condition(temp_f, desc)
                payload = {
                    "temperature_c": round(temp_f, 1) if temp_f is not None else None,
                    "weather_code": None,
                    "bucket": bucket,
                    "condition": condition,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "source": "wttr.in",
                    "attribution": "Weather data by wttr.in",
                }
                _WEATHER_CACHE[cache_key] = (now_mono + WEATHER_CACHE_TTL_SECONDS, payload)
                return dict(payload)
    except Exception:
        return None

    return None


def _pick_eligible_dishes(
    db: Session,
    *,
    user: User | None,
    city: str,
    keywords: tuple[str, ...],
    max_budget_inr: int | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    eff_diet, eff_allergens = resolve_effective_filters(user, None, None)
    budget = max_budget_inr
    if budget is None and user and user.profile and user.profile.default_budget_inr:
        budget = user.profile.default_budget_inr

    u_lat, u_lng, dist_src = resolve_user_coordinates(
        user.profile.lat if user and user.profile else None,
        user.profile.lng if user and user.profile else None,
        city,
        fallback_city=city,
    )

    restaurants = list(
        db.scalars(
            select(Restaurant)
            .options(joinedload(Restaurant.dishes))
            .where(Restaurant.city == city, Restaurant.is_open.is_(True))
            .order_by(Restaurant.rating.desc(), Restaurant.id.asc())
        )
        .unique()
        .all()
    )

    preferred: list[tuple[float, dict[str, Any]]] = []
    fallback: list[tuple[float, dict[str, Any]]] = []

    for r in restaurants:
        for d in r.dishes:
            if not dish_matches_diet(d, eff_diet):
                continue
            if dish_has_blocked_allergen(d, eff_allergens):
                continue
            if budget is not None and d.price > budget:
                continue
            name_low = d.name.lower()
            dto = build_dish_response(d, r, u_lat, u_lng, dist_src).model_dump(mode="json")
            score = float(d.rating) + float(r.rating) * 0.2
            if any(k in name_low for k in keywords):
                preferred.append((score, dto))
            else:
                fallback.append((score, dto))

    preferred.sort(key=lambda x: x[0], reverse=True)
    fallback.sort(key=lambda x: x[0], reverse=True)

    seen_names: set[str] = set()
    chosen: list[dict[str, Any]] = []
    for _score, item in preferred + fallback:
        base = item["name"].split("(")[0].strip().lower()
        if base in seen_names:
            continue
        seen_names.add(base)
        chosen.append(item)
        if len(chosen) >= limit:
            break
    return chosen


def get_time_recommendations(
    db: Session,
    *,
    user: User | None,
    city: str | None = None,
    tz_offset_minutes: int = IST_OFFSET_MINUTES,
    limit: int = 8,
) -> dict[str, Any]:
    target_city = normalize_city(city) if city else (user.profile.city if user and user.profile else "Bengaluru")
    safe_offset = max(-720, min(840, int(tz_offset_minutes)))
    local_now = datetime.now(timezone.utc) + timedelta(minutes=safe_offset)
    period = classify_time_period(local_now.hour)
    dishes = _pick_eligible_dishes(
        db, user=user, city=target_city, keywords=period["keywords"], limit=limit
    )
    return {
        "city": target_city,
        "local_time": local_now.strftime("%H:%M"),
        "period_id": period["id"],
        "period_label": period["label"],
        "hours": period["hours"],
        "tagline": period["tagline"],
        "dishes": dishes,
    }


def get_weather_recommendations(
    db: Session,
    *,
    user: User | None,
    city: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    tz_offset_minutes: int = IST_OFFSET_MINUTES,
    limit: int = 8,
) -> dict[str, Any]:
    target_city = normalize_city(city) if city else (user.profile.city if user and user.profile else "Bengaluru")
    if lat is not None and lng is not None:
        w_lat, w_lng = float(lat), float(lng)
        cache_key = f"coords:{round(w_lat, 2)}:{round(w_lng, 2)}"
    else:
        w_lat, w_lng = CITY_CENTROIDS[target_city]
        cache_key = f"city:{target_city}"

    weather = fetch_weather_for_coords(w_lat, w_lng, cache_key=cache_key)
    if weather is None:
        fallback_time = get_time_recommendations(
            db, user=user, city=target_city, tz_offset_minutes=tz_offset_minutes, limit=limit
        )
        return {
            "city": target_city,
            "weather": None,
            "fallback_used": True,
            "label": f"{fallback_time['period_label']} Picks",
            "tagline": "Live weather is temporarily unavailable — showing time-based recommendations instead.",
            "dishes": fallback_time["dishes"],
        }

    prof = WEATHER_PROFILES[weather["bucket"]]
    dishes = _pick_eligible_dishes(
        db, user=user, city=target_city, keywords=prof["keywords"], limit=limit
    )
    return {
        "city": target_city,
        "weather": weather,
        "fallback_used": False,
        "label": prof["label"],
        "tagline": prof["tagline"],
        "dishes": dishes,
    }
