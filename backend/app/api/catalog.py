"""Catalog APIs delegating business logic to shared backend.app.services.catalog."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.api.deps import get_optional_current_user
from backend.app.db.session import get_db
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.user import User
from backend.app.schemas.catalog import (
    DishResponse,
    DishSearchResponse,
    RestaurantListResponse,
    RestaurantMenuResponse,
    RestaurantResponse,
)
from backend.app.services import catalog as catalog_svc
from backend.app.services.eta import resolve_user_coordinates

router = APIRouter(tags=["catalog"])


def _parse_allergens_param(raw: str | None, repeated: list[str] | None) -> list[str]:
    items: list[str] = []
    if raw:
        items.extend(part.strip() for part in raw.split(",") if part.strip())
    if repeated:
        for entry in repeated:
            items.extend(part.strip() for part in entry.split(",") if part.strip())
    return items


@router.get("/restaurants", response_model=RestaurantListResponse)
def list_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    diet: str | None = Query(default=None),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude"
    ),
    allergen: list[str] | None = Query(
        default=None, description="Repeatable allergen exclusion parameter"
    ),
    price_band: int | None = Query(default=None, ge=1, le=4),
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    include_closed: bool = Query(
        default=False,
        description="False by default so closed restaurants are never recommended for ordering.",
    ),
    limit: int = Query(default=50, ge=1, le=120),
    offset: int = Query(default=0, ge=0),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> RestaurantListResponse:
    return catalog_svc.search_restaurants(
        db,
        user=current_user,
        city=city,
        cuisine=cuisine,
        search=search,
        diet=diet,
        exclude_allergens=_parse_allergens_param(exclude_allergens, allergen),
        price_band=price_band,
        max_price=max_price,
        min_rating=min_rating,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta_minutes=max_eta_minutes,
        include_closed=include_closed,
        limit=limit,
        offset=offset,
    )


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(
    restaurant_id: str,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> RestaurantResponse:
    restaurant = db.scalar(
        select(Restaurant)
        .options(joinedload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id.strip().upper())
    )
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    profile = current_user.profile if current_user else None
    u_lat, u_lng, dist_src = resolve_user_coordinates(
        profile.lat if profile else None,
        profile.lng if profile else None,
        profile.city if profile else None,
        fallback_city=restaurant.city,
    )
    rep_prep = min((d.prep_minutes for d in restaurant.dishes), default=15)
    return catalog_svc.build_restaurant_response(
        restaurant,
        u_lat,
        u_lng,
        dist_src,
        representative_prep_minutes=rep_prep,
        matching_dish_count=len(restaurant.dishes),
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def get_restaurant_menu(
    restaurant_id: str,
    diet: str | None = Query(default=None),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude"
    ),
    allergen: list[str] | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    return catalog_svc.get_restaurant_menu(
        db,
        restaurant_id,
        user=current_user,
        diet=diet,
        exclude_allergens=_parse_allergens_param(exclude_allergens, allergen),
        search=search,
        min_price=min_price,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
    )


@router.get("/dishes/search", response_model=DishSearchResponse)
def search_dishes(
    query: str | None = Query(default=None, max_length=120),
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    diet: str | None = Query(default=None),
    exclude_allergens: str | None = Query(default=None),
    allergen: list[str] | None = Query(default=None),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    include_closed: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> DishSearchResponse:
    catalog_svc.validate_numeric_ranges(min_spice, max_spice, min_price, max_price)
    effective_diet, effective_allergens = catalog_svc.resolve_effective_filters(
        current_user, diet, _parse_allergens_param(exclude_allergens, allergen)
    )
    normalized_city = catalog_svc.safe_normalize_city(city)

    stmt = (
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .options(joinedload(Dish.restaurant))
    )
    if not include_closed:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if normalized_city:
        stmt = stmt.where(Restaurant.city == normalized_city)
    if cuisine:
        stmt = stmt.where(
            Restaurant.cuisine.ilike(catalog_svc.escape_like(cuisine.strip()), escape="\\")
        )
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= min_rating)
    if query and query.strip():
        stmt = stmt.where(
            Dish.name.ilike(f"%{catalog_svc.escape_like(query.strip())}%", escape="\\")
        )

    dishes = list(
        db.scalars(stmt.order_by(Dish.rating.desc(), Dish.price.asc(), Dish.id.asc())).all()
    )
    profile = current_user.profile if current_user else None

    matches: list[DishResponse] = []
    for dish in dishes:
        r = dish.restaurant
        u_lat, u_lng, dist_src = catalog_svc.resolve_discovery_coords(
            profile, normalized_city, fallback_city=r.city
        )
        dish_resp = catalog_svc.build_dish_response(dish, r, u_lat, u_lng, dist_src)
        if catalog_svc.dish_passes_filters(
            dish,
            effective_diet=effective_diet,
            effective_allergens=effective_allergens,
            max_price=max_price,
            min_price=min_price,
            min_spice=min_spice,
            max_spice=max_spice,
            min_rating=min_rating,
            query=query,
            eta_minutes=dish_resp.eta_minutes,
            max_eta_minutes=max_eta_minutes,
        ):
            matches.append(dish_resp)

    return DishSearchResponse(
        total=len(matches),
        applied_diet=effective_diet,
        applied_allergens=effective_allergens,
        items=matches[offset : offset + limit],
    )


@router.get("/dishes/{dish_id}", response_model=DishResponse)
def get_dish(
    dish_id: str,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> DishResponse:
    dish = db.scalar(
        select(Dish)
        .options(joinedload(Dish.restaurant))
        .where(Dish.id == dish_id.strip().upper())
    )
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' not found.",
        )

    profile = current_user.profile if current_user else None
    u_lat, u_lng, dist_src = resolve_user_coordinates(
        profile.lat if profile else None,
        profile.lng if profile else None,
        profile.city if profile else None,
        fallback_city=dish.restaurant.city,
    )
    return catalog_svc.build_dish_response(dish, dish.restaurant, u_lat, u_lng, dist_src)
