"""Idempotent dataset seeder for Twiggy Genie (official IndiaAI Open Round 2 data).

Run from project root:
    python -m backend.app.db.seed
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.models.catalog import Dish, Restaurant


@dataclass(frozen=True)
class SeedSummary:
    restaurants_loaded: int
    dishes_loaded: int
    restaurants_in_db: int
    dishes_in_db: int
    closed_restaurants: int
    spice_zero_dishes: int
    duplicate_restaurant_dish_names: int


def _load_json(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON list in {path}")
    return data


def seed_catalog(db: Session, data_dir: Path | None = None) -> SeedSummary:
    """Idempotently upsert all restaurants and dishes preserving original IDs & fields.

    - Preserves exact `id` (`R001`..`R120`, `D0001`..`D3000`).
    - Preserves `description` verbatim (untrusted data, not sanitized away).
    - Preserves `is_open: false` closed restaurants.
    - Preserves `spice_level: 0` through `5`.
    - Preserves duplicate `(restaurant_id, name)` dish rows with distinct IDs.
    """
    settings = get_settings()
    base_dir = data_dir or settings.data_dir

    restaurants_raw = _load_json(base_dir / "restaurants.json")
    dishes_raw = _load_json(base_dir / "dishes.json")

    if len(restaurants_raw) != 120:
        raise ValueError(f"Expected 120 restaurants in dataset, found {len(restaurants_raw)}")
    if len(dishes_raw) != 3000:
        raise ValueError(f"Expected 3000 dishes in dataset, found {len(dishes_raw)}")

    dialect = db.bind.dialect.name if db.bind is not None else ""

    if dialect == "postgresql":
        r_stmt = pg_insert(Restaurant).values(
            [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "city": r["city"],
                    "cuisine": r["cuisine"],
                    "description": r["description"],
                    "lat": float(r["lat"]),
                    "lng": float(r["lng"]),
                    "rating": float(r["rating"]),
                    "open_hours": r["open_hours"],
                    "is_open": bool(r["is_open"]),
                    "price_band": int(r["price_band"]),
                }
                for r in restaurants_raw
            ]
        )
        r_upsert = r_stmt.on_conflict_do_update(
            index_elements=[Restaurant.id],
            set_={
                "name": r_stmt.excluded.name,
                "city": r_stmt.excluded.city,
                "cuisine": r_stmt.excluded.cuisine,
                "description": r_stmt.excluded.description,
                "lat": r_stmt.excluded.lat,
                "lng": r_stmt.excluded.lng,
                "rating": r_stmt.excluded.rating,
                "open_hours": r_stmt.excluded.open_hours,
                "is_open": r_stmt.excluded.is_open,
                "price_band": r_stmt.excluded.price_band,
            },
        )
        db.execute(r_upsert)

        # Upsert dishes in chunks for efficiency on remote Postgres (Neon)
        chunk_size = 500
        for start in range(0, len(dishes_raw), chunk_size):
            chunk = dishes_raw[start : start + chunk_size]
            d_stmt = pg_insert(Dish).values(
                [
                    {
                        "id": d["id"],
                        "restaurant_id": d["restaurant_id"],
                        "name": d["name"],
                        "veg_type": d["veg_type"],
                        "jain_friendly": bool(d["jain_friendly"]),
                        "spice_level": int(d["spice_level"]),
                        "allergens": list(d["allergens"]),
                        "price": int(d["price"]),
                        "prep_minutes": int(d["prep_minutes"]),
                        "rating": float(d["rating"]),
                    }
                    for d in chunk
                ]
            )
            d_upsert = d_stmt.on_conflict_do_update(
                index_elements=[Dish.id],
                set_={
                    "restaurant_id": d_stmt.excluded.restaurant_id,
                    "name": d_stmt.excluded.name,
                    "veg_type": d_stmt.excluded.veg_type,
                    "jain_friendly": d_stmt.excluded.jain_friendly,
                    "spice_level": d_stmt.excluded.spice_level,
                    "allergens": d_stmt.excluded.allergens,
                    "price": d_stmt.excluded.price,
                    "prep_minutes": d_stmt.excluded.prep_minutes,
                    "rating": d_stmt.excluded.rating,
                },
            )
            db.execute(d_upsert)
    else:
        for r in restaurants_raw:
            db.merge(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    description=r["description"],
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    rating=float(r["rating"]),
                    open_hours=r["open_hours"],
                    is_open=bool(r["is_open"]),
                    price_band=int(r["price_band"]),
                )
            )
        db.flush()
        for d in dishes_raw:
            db.merge(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d["jain_friendly"]),
                    spice_level=int(d["spice_level"]),
                    allergens=list(d["allergens"]),
                    price=int(d["price"]),
                    prep_minutes=int(d["prep_minutes"]),
                    rating=float(d["rating"]),
                )
            )

    db.commit()

    restaurants_in_db = db.scalar(select(func.count(Restaurant.id))) or 0
    dishes_in_db = db.scalar(select(func.count(Dish.id))) or 0
    closed_restaurants = (
        db.scalar(select(func.count(Restaurant.id)).where(Restaurant.is_open.is_(False)))
        or 0
    )
    spice_zero_dishes = (
        db.scalar(select(func.count(Dish.id)).where(Dish.spice_level == 0)) or 0
    )
    dup_subq = (
        select(Dish.restaurant_id, Dish.name)
        .group_by(Dish.restaurant_id, Dish.name)
        .having(func.count(Dish.id) > 1)
        .subquery()
    )
    dup_pairs = db.scalar(select(func.count()).select_from(dup_subq)) or 0

    return SeedSummary(
        restaurants_loaded=len(restaurants_raw),
        dishes_loaded=len(dishes_raw),
        restaurants_in_db=restaurants_in_db,
        dishes_in_db=dishes_in_db,
        closed_restaurants=closed_restaurants,
        spice_zero_dishes=spice_zero_dishes,
        duplicate_restaurant_dish_names=dup_pairs,
    )


def main() -> None:
    db = SessionLocal()
    try:
        summary = seed_catalog(db)
        print("Twiggy Genie seed complete:")
        print(f"  Restaurants loaded / in DB : {summary.restaurants_loaded} / {summary.restaurants_in_db}")
        print(f"  Dishes loaded / in DB      : {summary.dishes_loaded} / {summary.dishes_in_db}")
        print(f"  Closed restaurants         : {summary.closed_restaurants}")
        print(f"  Dishes with spice_level=0  : {summary.spice_zero_dishes}")
        print(f"  Duplicate (rest,name) pairs: {summary.duplicate_restaurant_dish_names}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
