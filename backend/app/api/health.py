"""Health check endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.models.catalog import Dish, Restaurant

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
        restaurant_count = db.scalar(select(func.count(Restaurant.id))) or 0
        dish_count = db.scalar(select(func.count(Dish.id))) or 0
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connectivity check failed.",
        ) from None
    return {
        "status": "ok",
        "database": "connected",
        "restaurants_seeded": restaurant_count,
        "dishes_seeded": dish_count,
    }
