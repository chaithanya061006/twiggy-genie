"""Distance-based delivery ETA calculation.

Assumptions (configurable via .env):
- Great-circle distance is computed with the Haversine formula between
  restaurant (lat, lng) and user delivery (lat, lng).
- A road-distance multiplier (default: 1.3x) converts straight-line distance
  into approximate urban road distance.
- Average courier travel speed defaults to 20.0 km/h (urban Indian traffic).
- A fixed handoff/pickup buffer (default: 5 minutes) is added to every delivery.
- Minimum travel time is 1 minute for non-zero distance.
- If user coordinates are not set, the city centroid derived from restaurants.json
  is used and flagged in `distance_source`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from backend.app.core.config import get_settings
from backend.app.core.constants import CITY_CENTROIDS

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class ETAResult:
    distance_km: float
    travel_minutes: int
    handoff_minutes: int
    prep_minutes: int
    eta_minutes: int
    distance_source: str


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def resolve_user_coordinates(
    user_lat: float | None,
    user_lng: float | None,
    city: str | None,
    fallback_city: str,
) -> tuple[float, float, str]:
    if user_lat is not None and user_lng is not None:
        return user_lat, user_lng, "user_coordinates"
    if city and city in CITY_CENTROIDS:
        lat, lng = CITY_CENTROIDS[city]
        return lat, lng, f"city_centroid:{city}"
    lat, lng = CITY_CENTROIDS.get(fallback_city, CITY_CENTROIDS["Bengaluru"])
    return lat, lng, f"city_centroid:{fallback_city}"


def estimate_eta(
    restaurant_lat: float,
    restaurant_lng: float,
    prep_minutes: int,
    user_lat: float,
    user_lng: float,
    *,
    distance_source: str = "user_coordinates",
) -> ETAResult:
    settings = get_settings()
    straight_km = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    road_km = straight_km * settings.road_distance_multiplier
    raw_travel = (road_km / settings.avg_delivery_speed_kmph) * 60.0
    travel_minutes = max(1, round(raw_travel)) if straight_km > 0.01 else 0
    handoff = settings.base_handoff_minutes
    eta_minutes = prep_minutes + travel_minutes + handoff
    return ETAResult(
        distance_km=round(road_km, 2),
        travel_minutes=travel_minutes,
        handoff_minutes=handoff,
        prep_minutes=prep_minutes,
        eta_minutes=eta_minutes,
        distance_source=distance_source,
    )
