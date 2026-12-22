"""Phase 9 Time-of-Day & Weather-based recommendation endpoints (optional auth)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_optional_current_user
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.services import recommendations as rec_svc

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("/time")
def time_based_recommendations(
    city: str | None = Query(default=None),
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    limit: int = Query(default=6, ge=1, le=20),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return rec_svc.get_time_recommendations(
        db, user=current_user, city=city, tz_offset_minutes=tz_offset_minutes, limit=limit
    )


@router.get("/weather")
def weather_based_recommendations(
    city: str | None = Query(default=None),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    limit: int = Query(default=6, ge=1, le=20),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return rec_svc.get_weather_recommendations(
        db, user=current_user, city=city, lat=lat, lng=lng, tz_offset_minutes=tz_offset_minutes, limit=limit
    )


@router.get("/combined")
def combined_recommendations(
    city: str | None = Query(default=None),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    limit: int = Query(default=6, ge=1, le=20),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return {
        "time": rec_svc.get_time_recommendations(
            db, user=current_user, city=city, tz_offset_minutes=tz_offset_minutes, limit=limit
        ),
        "weather": rec_svc.get_weather_recommendations(
            db, user=current_user, city=city, lat=lat, lng=lng, tz_offset_minutes=tz_offset_minutes, limit=limit
        ),
    }
