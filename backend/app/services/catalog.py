"""Reusable catalog query services shared by FastAPI REST routes and Phase 4 MCP tools."""

from __future__ import annotations

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.constants import normalize_city
from backend.app.guardrails.safety import GuardrailError
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.user import User
from backend.app.schemas.catalog import (
    DishResponse,
    ETAResponse,
    RestaurantListResponse,
    RestaurantMenuResponse,
    RestaurantResponse,
)
from backend.app.services.dietary import (
    dish_has_blocked_allergen,
    dish_matches_diet,
    resolve_effective_allergens,
    resolve_effective_diet,
)
from backend.app.services.eta import estimate_eta, resolve_user_coordinates


def escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters so user text is matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validate_numeric_ranges(
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
) -> None:
    if min_spice is not None and max_spice is not None and min_spice > max_spice:
        raise GuardrailError(
            "INVALID_RANGE",
            "min_spice cannot exceed max_spice.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if min_price is not None and max_price is not None and min_price > max_price:
        raise GuardrailError(
            "INVALID_RANGE",
            "min_price cannot exceed max_price.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )


def resolve_effective_filters(
    user: User | None,
    diet: str | None,
    exclude_allergens: list[str] | None,
) -> tuple[str | None, list[str]]:
    profile = user.profile if user else None
    try:
        eff_diet = resolve_effective_diet(profile, diet)
        eff_allergens = resolve_effective_allergens(profile, exclude_allergens)
    except ValueError as exc:
        raise GuardrailError(
            "INVALID_FILTER",
            str(exc),
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from None
    return eff_diet, eff_allergens


def safe_normalize_city(city: str | None) -> str | None:
    if not city:
        return None
    try:
        return normalize_city(city)
    except ValueError as exc:
        raise GuardrailError(
            "INVALID_CITY",
            str(exc),
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from None


def resolve_discovery_coords(
    profile,
    normalized_city: str | None,
    fallback_city: str,
) -> tuple[float, float, str]:
    """Use target city centroid when explicitly browsing a city different from profile.city."""
    if normalized_city and profile and profile.city != normalized_city:
        return resolve_user_coordinates(
            None, None, normalized_city, fallback_city=fallback_city
        )
    return resolve_user_coordinates(
        profile.lat if profile else None,
        profile.lng if profile else None,
        profile.city if profile else normalized_city,
        fallback_city=fallback_city,
    )


def build_dish_response(
    dish: Dish,
    restaurant: Restaurant,
    user_lat: float,
    user_lng: float,
    distance_source: str,
) -> DishResponse:
    eta = estimate_eta(
        restaurant.lat,
        restaurant.lng,
        dish.prep_minutes,
        user_lat,
        user_lng,
        distance_source=distance_source,
    )
    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens or []),
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        eta_minutes=eta.eta_minutes,
        eta_breakdown=ETAResponse(
            distance_km=eta.distance_km,
            travel_minutes=eta.travel_minutes,
            handoff_minutes=eta.handoff_minutes,
            prep_minutes=eta.prep_minutes,
            eta_minutes=eta.eta_minutes,
            distance_source=eta.distance_source,
        ),
        can_order=bool(restaurant.is_open),
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city,
        restaurant_is_open=restaurant.is_open,
    )


def build_restaurant_response(
    restaurant: Restaurant,
    user_lat: float,
    user_lng: float,
    distance_source: str,
    *,
    representative_prep_minutes: int | None = None,
    matching_dish_count: int | None = None,
) -> RestaurantResponse:
    eta = None
    if representative_prep_minutes is not None:
        eta = estimate_eta(
            restaurant.lat,
            restaurant.lng,
            representative_prep_minutes,
            user_lat,
            user_lng,
            distance_source=distance_source,
        )
    return RestaurantResponse(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        can_order=bool(restaurant.is_open),
        price_band=restaurant.price_band,
        estimated_eta_minutes=eta.eta_minutes if eta else None,
        estimated_distance_km=eta.distance_km if eta else None,
        eta_distance_source=eta.distance_source if eta else None,
        matching_dish_count=matching_dish_count,
    )


def dish_passes_filters(
    dish: Dish,
    *,
    effective_diet: str | None,
    effective_allergens: list[str],
    max_price: int | None = None,
    min_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    query: str | None = None,
    eta_minutes: int | None = None,
    max_eta_minutes: int | None = None,
) -> bool:
    if not dish_matches_diet(dish, effective_diet):
        return False
    if dish_has_blocked_allergen(dish, effective_allergens):
        return False
    if max_price is not None and dish.price > max_price:
        return False
    if min_price is not None and dish.price < min_price:
        return False
    if min_spice is not None and dish.spice_level < min_spice:
        return False
    if max_spice is not None and dish.spice_level > max_spice:
        return False
    if min_rating is not None and dish.rating < min_rating:
        return False
    if query and query.strip().lower() not in dish.name.lower():
        return False
    if max_eta_minutes is not None and eta_minutes is not None and eta_minutes > max_eta_minutes:
        return False
    return True


def search_restaurants(
    db: Session,
    *,
    user: User | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    search: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    price_band: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    include_closed: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> RestaurantListResponse:
    validate_numeric_ranges(min_spice, max_spice)
    effective_diet, effective_allergens = resolve_effective_filters(
        user, diet, exclude_allergens
    )
    normalized_city = safe_normalize_city(city)

    stmt = select(Restaurant).options(joinedload(Restaurant.dishes))
    if not include_closed:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if normalized_city:
        stmt = stmt.where(Restaurant.city == normalized_city)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(escape_like(cuisine.strip()), escape="\\"))
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if search and search.strip():
        needle = search.strip()
        pattern = f"%{escape_like(needle)}%"
        dish_name_match = (
            select(Dish.id)
            .where(
                Dish.restaurant_id == Restaurant.id,
                Dish.name.ilike(pattern, escape="\\"),
            )
            .exists()
        )
        stmt = stmt.where(
            Restaurant.name.ilike(pattern, escape="\\")
            | Restaurant.cuisine.ilike(pattern, escape="\\")
            | Restaurant.id.ilike(pattern, escape="\\")
            | dish_name_match
        )

    restaurants = list(
        db.scalars(stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())).unique().all()
    )
    profile = user.profile if user else None
    results: list[RestaurantResponse] = []
    search_low = search.strip().lower() if search and search.strip() else None
    require_dish_match = any(
        [
            effective_diet is not None,
            bool(effective_allergens),
            max_price is not None,
            min_spice is not None,
            max_spice is not None,
            max_eta_minutes is not None,
        ]
    )

    for r in restaurants:
        u_lat, u_lng, dist_src = resolve_discovery_coords(
            profile, normalized_city, fallback_city=r.city
        )
        # If `search` matched ONLY via a dish name (not restaurant name/cuisine/id),
        # require that the matching dish itself satisfies diet, allergen, price, spice & ETA filters.
        restaurant_meta_match = bool(
            search_low
            and (
                search_low in r.name.lower()
                or search_low in r.cuisine.lower()
                or search_low in r.id.lower()
            )
        )
        dish_query_filter = search_low if (search_low and not restaurant_meta_match) else None

        matching_preps: list[int] = []
        for d in r.dishes:
            eta_res = estimate_eta(
                r.lat, r.lng, d.prep_minutes, u_lat, u_lng, distance_source=dist_src
            )
            if dish_passes_filters(
                d,
                effective_diet=effective_diet,
                effective_allergens=effective_allergens,
                max_price=max_price,
                min_spice=min_spice,
                max_spice=max_spice,
                query=dish_query_filter,
                eta_minutes=eta_res.eta_minutes,
                max_eta_minutes=max_eta_minutes,
            ):
                matching_preps.append(d.prep_minutes)

        if (require_dish_match or dish_query_filter) and not matching_preps:
            continue

        rep_prep = (
            min(matching_preps)
            if matching_preps
            else min((d.prep_minutes for d in r.dishes), default=15)
        )
        results.append(
            build_restaurant_response(
                r,
                u_lat,
                u_lng,
                dist_src,
                representative_prep_minutes=rep_prep,
                matching_dish_count=len(matching_preps),
            )
        )

    return RestaurantListResponse(
        total=len(results),
        items=results[offset : offset + limit],
        applied_diet=effective_diet,
        applied_allergens=effective_allergens,
        excluded_closed_by_default=not include_closed,
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    user: User | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    search: str | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
) -> RestaurantMenuResponse:
    validate_numeric_ranges(min_spice, max_spice, min_price, max_price)
    effective_diet, effective_allergens = resolve_effective_filters(
        user, diet, exclude_allergens
    )

    restaurant = db.scalar(
        select(Restaurant)
        .options(joinedload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id.strip().upper())
    )
    if restaurant is None:
        raise GuardrailError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{restaurant_id}' not found.",
            http_status=status.HTTP_404_NOT_FOUND,
        )

    profile = user.profile if user else None
    u_lat, u_lng, dist_src = resolve_user_coordinates(
        profile.lat if profile else None,
        profile.lng if profile else None,
        profile.city if profile else None,
        fallback_city=restaurant.city,
    )

    items: list[DishResponse] = []
    for dish in sorted(restaurant.dishes, key=lambda d: d.id):
        dish_resp = build_dish_response(dish, restaurant, u_lat, u_lng, dist_src)
        if dish_passes_filters(
            dish,
            effective_diet=effective_diet,
            effective_allergens=effective_allergens,
            max_price=max_price,
            min_price=min_price,
            min_spice=min_spice,
            max_spice=max_spice,
            min_rating=min_rating,
            query=search,
            eta_minutes=dish_resp.eta_minutes,
            max_eta_minutes=max_eta_minutes,
        ):
            items.append(dish_resp)

    rep_prep = min(
        (d.prep_minutes for d in items),
        default=min((d.prep_minutes for d in restaurant.dishes), default=15),
    )
    return RestaurantMenuResponse(
        restaurant=build_restaurant_response(
            restaurant,
            u_lat,
            u_lng,
            dist_src,
            representative_prep_minutes=rep_prep,
            matching_dish_count=len(items),
        ),
        total_dishes_on_menu=len(restaurant.dishes),
        eligible_dish_count=len(items),
        applied_diet=effective_diet,
        applied_allergens=effective_allergens,
        items=items,
    )
