"""Reusable, transaction-safe commerce services powering REST APIs and Phase 4 MCP tools.

Monetary policy:
- Uses exact original dataset prices (`Dish.price`, INR).
- Computes all totals with `Decimal` quantized to 0.01 (`ROUND_HALF_UP`).
- Unspecified additional charges (`delivery_fee_inr`, `gst_rate`) default to 0.

Safety policy:
- Hard-blocks closed restaurants, diet violations, allergen conflicts, invalid dish IDs,
  invalid quantities, cross-user access, and unapproved budget overruns.
- Any cart mutation or relevant profile change immediately invalidates open confirmations.
- High-value orders (> ₹2,000) require a separate server-side approval stage issuing a
  distinct approval receipt bound to the same preview & cart snapshot hash.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import get_settings
from backend.app.core.constants import (
    CITY_CENTROIDS,
    CONFIRMATION_STATE_AWAITING_HIGH_VALUE,
    CONFIRMATION_STATE_HIGH_VALUE_APPROVED,
    CONFIRMATION_STATE_INVALIDATED,
    CONFIRMATION_STATE_PREVIEWED,
    CONFIRMATION_STATE_USED,
    ORDER_STATUS_PLACED,
    strictest_diet,
)
from backend.app.core.security import generate_opaque_token, hash_token
from backend.app.guardrails.safety import GuardrailError
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.commerce import (
    Cart,
    CartItem,
    Order,
    OrderConfirmation,
    OrderItem,
)
from backend.app.models.user import User, UserProfile
from backend.app.schemas.commerce import (
    CartItemResponse,
    CartPricingResponse,
    CartResponse,
    HighValueApprovalResponse,
    OrderItemResponse,
    OrderListResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderTimelineResponse,
)
from backend.app.services.dietary import (
    check_dish_safety,
    resolve_effective_allergens,
    resolve_effective_diet,
)
from backend.app.services.eta import estimate_eta, resolve_user_coordinates
from backend.app.services.lifecycle import (
    is_order_cancellable,
    sync_order_lifecycle,
    transition_order_status,
)

TWO_DP = Decimal("0.01")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _money(value: Decimal | int | float) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _effective_constraints(
    profile: UserProfile,
    cart: Cart,
    *,
    extra_diet: str | None = None,
    extra_allergens: list[str] | None = None,
    max_budget_inr: int | None = None,
) -> tuple[str | None, list[str], int | None]:
    """Combine profile + persisted cart + request constraints (strictest only, never weakens)."""
    merged_diet = resolve_effective_diet(profile, cart.active_diet)
    merged_diet = strictest_diet(merged_diet, extra_diet)

    merged_allergens = set(resolve_effective_allergens(profile, list(cart.active_allergens or [])))
    if extra_allergens:
        merged_allergens.update(resolve_effective_allergens(None, extra_allergens))

    budgets = [
        b
        for b in (profile.default_budget_inr, cart.active_budget_inr, max_budget_inr)
        if b is not None
    ]
    effective_budget = min(budgets) if budgets else None
    return merged_diet, sorted(merged_allergens), effective_budget


def _cart_snapshot_hash(cart: Cart) -> str:
    """Deterministic SHA-256 hash binding confirmation to exact cart contents & prices."""
    ordered_items = sorted(
        (
            {
                "dish_id": item.dish_id,
                "quantity": item.quantity,
                "unit_price_inr": str(_money(item.dish.price)) if item.dish else "0.00",
            }
            for item in cart.items
        ),
        key=lambda x: x["dish_id"],
    )
    payload = {
        "restaurant_id": cart.restaurant_id,
        "version": cart.version,
        "items": ordered_items,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _profile_snapshot_hash(profile: UserProfile) -> str:
    """Hash relevant profile fields so changes invalidate pending confirmations."""
    payload = {
        "diet": profile.diet,
        "allergens": sorted(profile.allergens or []),
        "default_budget_inr": profile.default_budget_inr,
        "city": profile.city,
        "address": profile.address or "",
        "lat": profile.lat,
        "lng": profile.lng,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _compute_pricing(items: list[CartItem]) -> CartPricingResponse:
    settings = get_settings()
    subtotal = sum(
        (_money(item.dish.price) * item.quantity for item in items),
        start=Decimal("0.00"),
    )
    subtotal = _money(subtotal)
    if not items:
        return CartPricingResponse(
            subtotal_inr=Decimal("0.00"),
            delivery_fee_inr=Decimal("0.00"),
            gst_inr=Decimal("0.00"),
            total_inr=Decimal("0.00"),
        )
    delivery_fee = _money(settings.delivery_fee_inr)
    gst = _money(subtotal * Decimal(str(settings.gst_rate)))
    total = _money(subtotal + delivery_fee + gst)
    return CartPricingResponse(
        subtotal_inr=subtotal,
        delivery_fee_inr=delivery_fee,
        gst_inr=gst,
        total_inr=total,
    )


def _compute_cart_eta(
    restaurant: Restaurant | None,
    items: list[CartItem],
    profile: UserProfile,
    *,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
    delivery_city: str | None = None,
) -> tuple[int | None, float | None, str | None]:
    if restaurant is None or not items:
        return None, None, None
    max_prep = max(item.dish.prep_minutes for item in items)
    u_lat, u_lng, dist_src = resolve_user_coordinates(
        delivery_lat if delivery_lat is not None else profile.lat,
        delivery_lng if delivery_lng is not None else profile.lng,
        delivery_city or profile.city,
        fallback_city=restaurant.city,
    )
    eta = estimate_eta(
        restaurant.lat,
        restaurant.lng,
        max_prep,
        u_lat,
        u_lng,
        distance_source=dist_src,
    )
    return eta.eta_minutes, eta.distance_km, eta.distance_source


def _build_cart_item_responses(items: list[CartItem]) -> list[CartItemResponse]:
    return [
        CartItemResponse(
            dish_id=item.dish.id,
            restaurant_id=item.dish.restaurant_id,
            name=item.dish.name,
            quantity=item.quantity,
            unit_price_inr=_money(item.dish.price),
            line_total_inr=_money(_money(item.dish.price) * item.quantity),
            veg_type=item.dish.veg_type,
            jain_friendly=item.dish.jain_friendly,
            spice_level=item.dish.spice_level,
            allergens=list(item.dish.allergens or []),
            prep_minutes=item.dish.prep_minutes,
        )
        for item in sorted(items, key=lambda i: i.dish_id)
    ]


def _check_budget(
    total_inr: Decimal,
    effective_budget_inr: int | None,
    *,
    profile_budget_inr: int | None = None,
    cart_budget_inr: int | None = None,
    request_budget_inr: int | None = None,
) -> None:
    if effective_budget_inr is not None and total_inr > _money(effective_budget_inr):
        if request_budget_inr is not None and request_budget_inr == effective_budget_inr:
            budget_source = "request"
        elif cart_budget_inr is not None and cart_budget_inr == effective_budget_inr:
            budget_source = "cart"
        else:
            budget_source = "profile"
        raise GuardrailError(
            "BUDGET_EXCEEDED",
            (
                f"Projected total ₹{total_inr} exceeds your active {budget_source} budget "
                f"of ₹{effective_budget_inr}. Your cart was left unchanged — please reduce "
                "quantity or explicitly increase your budget."
            ),
            http_status=status.HTTP_400_BAD_REQUEST,
            details={
                "projected_total_inr": str(total_inr),
                "effective_budget_inr": effective_budget_inr,
                "budget_source": budget_source,
                "suggested_action": "Reduce quantity or explicitly increase your budget.",
                "cart_modified": False,
            },
        )


def _assert_dish_and_restaurant_allowed(
    dish: Dish | None,
    restaurant: Restaurant | None,
    effective_diet: str | None,
    effective_allergens: list[str],
    dish_id: str,
) -> tuple[Dish, Restaurant]:
    if dish is None or restaurant is None:
        raise GuardrailError(
            "DISH_NOT_FOUND",
            f"Dish '{dish_id}' does not exist.",
            http_status=status.HTTP_404_NOT_FOUND,
        )
    if not restaurant.is_open:
        raise GuardrailError(
            "RESTAURANT_CLOSED",
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed and cannot take orders.",
            http_status=status.HTTP_409_CONFLICT,
            details={"restaurant_id": restaurant.id, "is_open": False},
        )
    is_safe, reasons = check_dish_safety(dish, effective_diet, effective_allergens)
    if not is_safe:
        code = "ALLERGEN_CONFLICT" if any("Allergen" in r for r in reasons) else "DIET_VIOLATION"
        raise GuardrailError(
            code,
            " ".join(reasons),
            http_status=status.HTTP_400_BAD_REQUEST,
            details={"dish_id": dish.id, "reasons": reasons},
        )
    return dish, restaurant


def invalidate_open_confirmations(
    db: Session,
    user_id: uuid.UUID,
    reason: str,
    *,
    cart_id: uuid.UUID | None = None,
) -> int:
    """Invalidate every unused, non-invalidated confirmation for this user (or cart)."""
    stmt = select(OrderConfirmation).where(
        OrderConfirmation.user_id == user_id,
        OrderConfirmation.is_used.is_(False),
        OrderConfirmation.confirmation_state.in_(
            [
                CONFIRMATION_STATE_PREVIEWED,
                CONFIRMATION_STATE_AWAITING_HIGH_VALUE,
                CONFIRMATION_STATE_HIGH_VALUE_APPROVED,
            ]
        ),
    )
    if cart_id is not None:
        stmt = stmt.where(OrderConfirmation.cart_id == cart_id)

    rows = list(db.scalars(stmt).all())
    now = _utcnow()
    for row in rows:
        row.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        row.invalidation_reason = reason
        row.invalidated_at = now
        db.add(row)
    return len(rows)


def _load_cart_with_items(
    db: Session, user_id: uuid.UUID, *, for_update: bool = False
) -> Cart:
    if for_update:
        lock_stmt = select(Cart).where(Cart.user_id == user_id).with_for_update()
        cart = db.scalar(lock_stmt)
        if cart is None:
            cart = Cart(user_id=user_id, active_allergens=[], version=1)
            db.add(cart)
            db.flush()
            cart = db.scalar(lock_stmt)
            assert cart is not None
        db.refresh(cart, attribute_names=["items"])
        for item in cart.items:
            _ = item.dish  # ensure loaded
        return cart

    stmt = (
        select(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .where(Cart.user_id == user_id)
    )
    cart = db.scalar(stmt)
    if cart is None:
        cart = Cart(user_id=user_id, active_allergens=[], version=1)
        db.add(cart)
        db.commit()
        cart = db.scalar(stmt)
        assert cart is not None
    return cart


def _build_cart_response(db: Session, cart: Cart, profile: UserProfile) -> CartResponse:
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    item_responses = _build_cart_item_responses(cart.items)
    pricing = _compute_pricing(cart.items)
    eff_diet, eff_allergens, eff_budget = _effective_constraints(profile, cart)
    eta_min, dist_km, dist_src = _compute_cart_eta(restaurant, cart.items, profile)
    return CartResponse(
        id=cart.id,
        user_id=cart.user_id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        version=cart.version,
        item_count=len(item_responses),
        total_quantity=sum(i.quantity for i in item_responses),
        items=item_responses,
        pricing=pricing,
        effective_diet=eff_diet,
        effective_allergens=eff_allergens,
        effective_budget_inr=eff_budget,
        eta_minutes=eta_min,
        eta_distance_km=dist_km,
        eta_distance_source=dist_src,
        updated_at=cart.updated_at,
    )


def _persist_request_constraints(
    cart: Cart,
    *,
    max_budget_inr: int | None = None,
    extra_diet: str | None = None,
    extra_allergens: list[str] | None = None,
) -> None:
    if max_budget_inr is not None:
        cart.active_budget_inr = (
            min(cart.active_budget_inr, max_budget_inr)
            if cart.active_budget_inr is not None
            else max_budget_inr
        )
    if extra_diet is not None:
        cart.active_diet = strictest_diet(cart.active_diet, extra_diet)
    if extra_allergens:
        merged = set(cart.active_allergens or [])
        merged.update(extra_allergens)
        cart.active_allergens = sorted(merged)


def _bump_cart_and_invalidate(db: Session, cart: Cart, reason: str) -> None:
    cart.version += 1
    cart.updated_at = _utcnow()
    db.add(cart)
    invalidate_open_confirmations(db, cart.user_id, reason, cart_id=cart.id)


# =========================================================================
# Cart Operations (MCP-ready)
# =========================================================================

def view_cart(db: Session, user: User) -> CartResponse:
    cart = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, cart, user.profile)


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    *,
    replace_cart: bool = False,
    max_budget_inr: int | None = None,
    extra_diet: str | None = None,
    extra_allergens: list[str] | None = None,
) -> CartResponse:
    if quantity < 1 or quantity > 50:
        raise GuardrailError(
            "INVALID_QUANTITY",
            "Quantity must be between 1 and 50.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    normalized_dish_id = dish_id.strip().upper()
    dish = db.scalar(
        select(Dish)
        .options(joinedload(Dish.restaurant))
        .where(Dish.id == normalized_dish_id)
    )
    restaurant = dish.restaurant if dish else None

    cart = _load_cart_with_items(db, user.id, for_update=True)
    eff_diet, eff_allergens, eff_budget = _effective_constraints(
        user.profile,
        cart,
        extra_diet=extra_diet,
        extra_allergens=extra_allergens,
        max_budget_inr=max_budget_inr,
    )

    dish, restaurant = _assert_dish_and_restaurant_allowed(
        dish, restaurant, eff_diet, eff_allergens, normalized_dish_id
    )

    # Single-restaurant cart enforcement
    clearing_for_new_restaurant = False
    if cart.items and cart.restaurant_id and cart.restaurant_id != restaurant.id:
        if not replace_cart:
            raise GuardrailError(
                "RESTAURANT_CONFLICT",
                (
                    f"Your cart already contains items from restaurant '{cart.restaurant_id}'. "
                    f"Pass replace_cart=true to explicitly clear it before adding from '{restaurant.id}'."
                ),
                http_status=status.HTTP_409_CONFLICT,
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": restaurant.id,
                },
            )
        clearing_for_new_restaurant = True

    # Project cart items to verify budget BEFORE mutating
    if clearing_for_new_restaurant:
        projected_subtotal = _money(_money(dish.price) * quantity)
    else:
        projected_subtotal = Decimal("0.00")
        found = False
        for item in cart.items:
            if item.dish_id == dish.id:
                new_qty = item.quantity + quantity
                if new_qty > 50:
                    raise GuardrailError(
                        "INVALID_QUANTITY",
                        "Total quantity per dish cannot exceed 50.",
                        http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    )
                projected_subtotal += _money(item.dish.price) * new_qty
                found = True
            else:
                projected_subtotal += _money(item.dish.price) * item.quantity
        if not found:
            projected_subtotal += _money(dish.price) * quantity

    settings = get_settings()
    projected_total = _money(
        projected_subtotal
        + _money(settings.delivery_fee_inr)
        + _money(projected_subtotal * Decimal(str(settings.gst_rate)))
    )
    _check_budget(
        projected_total,
        eff_budget,
        profile_budget_inr=user.profile.default_budget_inr,
        cart_budget_inr=cart.active_budget_inr,
        request_budget_inr=max_budget_inr,
    )

    # Apply mutation
    if clearing_for_new_restaurant:
        for old_item in list(cart.items):
            db.delete(old_item)
        cart.items.clear()
        cart.restaurant_id = restaurant.id

    existing = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing is not None:
        existing.quantity += quantity
        db.add(existing)
    else:
        new_item = CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity)
        db.add(new_item)
        cart.items.append(new_item)
        cart.restaurant_id = restaurant.id

    _persist_request_constraints(
        cart,
        max_budget_inr=max_budget_inr,
        extra_diet=extra_diet,
        extra_allergens=extra_allergens,
    )
    _bump_cart_and_invalidate(db, cart, "cart_item_added")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


def update_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
    *,
    max_budget_inr: int | None = None,
) -> CartResponse:
    if quantity < 1 or quantity > 50:
        raise GuardrailError(
            "INVALID_QUANTITY",
            "Quantity must be between 1 and 50.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    normalized_dish_id = dish_id.strip().upper()
    cart = _load_cart_with_items(db, user.id, for_update=True)
    target = next((i for i in cart.items if i.dish_id == normalized_dish_id), None)
    if target is None:
        raise GuardrailError(
            "CART_ITEM_NOT_FOUND",
            f"Dish '{normalized_dish_id}' is not in your cart.",
            http_status=status.HTTP_404_NOT_FOUND,
        )

    restaurant = db.get(Restaurant, target.dish.restaurant_id)
    eff_diet, eff_allergens, eff_budget = _effective_constraints(
        user.profile, cart, max_budget_inr=max_budget_inr
    )
    _assert_dish_and_restaurant_allowed(
        target.dish, restaurant, eff_diet, eff_allergens, normalized_dish_id
    )

    projected_subtotal = Decimal("0.00")
    for item in cart.items:
        qty = quantity if item.dish_id == normalized_dish_id else item.quantity
        projected_subtotal += _money(item.dish.price) * qty

    settings = get_settings()
    projected_total = _money(
        projected_subtotal
        + _money(settings.delivery_fee_inr)
        + _money(projected_subtotal * Decimal(str(settings.gst_rate)))
    )
    _check_budget(
        projected_total,
        eff_budget,
        profile_budget_inr=user.profile.default_budget_inr,
        cart_budget_inr=cart.active_budget_inr,
        request_budget_inr=max_budget_inr,
    )

    target.quantity = quantity
    db.add(target)
    _persist_request_constraints(cart, max_budget_inr=max_budget_inr)
    _bump_cart_and_invalidate(db, cart, "cart_item_updated")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


def remove_cart_item(db: Session, user: User, dish_id: str) -> CartResponse:
    normalized_dish_id = dish_id.strip().upper()
    cart = _load_cart_with_items(db, user.id, for_update=True)
    target = next((i for i in cart.items if i.dish_id == normalized_dish_id), None)
    if target is None:
        raise GuardrailError(
            "CART_ITEM_NOT_FOUND",
            f"Dish '{normalized_dish_id}' is not in your cart.",
            http_status=status.HTTP_404_NOT_FOUND,
        )

    db.delete(target)
    cart.items.remove(target)
    if not cart.items:
        cart.restaurant_id = None
    _bump_cart_and_invalidate(db, cart, "cart_item_removed")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


def replace_cart_item(
    db: Session,
    user: User,
    old_dish_id: str,
    new_dish_id: str,
    quantity: int | None = None,
    *,
    max_budget_inr: int | None = None,
) -> CartResponse:
    old_id = old_dish_id.strip().upper()
    new_id = new_dish_id.strip().upper()

    cart = _load_cart_with_items(db, user.id, for_update=True)
    old_item = next((i for i in cart.items if i.dish_id == old_id), None)
    if old_item is None:
        raise GuardrailError(
            "CART_ITEM_NOT_FOUND",
            f"Dish '{old_id}' is not in your cart.",
            http_status=status.HTTP_404_NOT_FOUND,
        )

    new_qty = quantity if quantity is not None else old_item.quantity
    if new_qty < 1 or new_qty > 50:
        raise GuardrailError(
            "INVALID_QUANTITY",
            "Quantity must be between 1 and 50.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    new_dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == new_id)
    )
    new_rest = new_dish.restaurant if new_dish else None
    eff_diet, eff_allergens, eff_budget = _effective_constraints(
        user.profile, cart, max_budget_inr=max_budget_inr
    )
    new_dish, new_rest = _assert_dish_and_restaurant_allowed(
        new_dish, new_rest, eff_diet, eff_allergens, new_id
    )

    if len(cart.items) > 1 and new_rest.id != cart.restaurant_id:
        raise GuardrailError(
            "RESTAURANT_CONFLICT",
            (
                f"Cannot replace '{old_id}' with '{new_id}' from a different restaurant "
                f"('{new_rest.id}') while other items from '{cart.restaurant_id}' remain in the cart."
            ),
            http_status=status.HTTP_409_CONFLICT,
        )

    # Project total safely before mutating
    existing_new = next((i for i in cart.items if i.dish_id == new_id and i.dish_id != old_id), None)
    projected_subtotal = Decimal("0.00")
    for item in cart.items:
        if item.dish_id == old_id:
            continue
        if existing_new and item.dish_id == existing_new.dish_id:
            merged_qty = item.quantity + new_qty
            if merged_qty > 50:
                raise GuardrailError(
                    "INVALID_QUANTITY",
                    "Total quantity per dish cannot exceed 50.",
                    http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            projected_subtotal += _money(item.dish.price) * merged_qty
        else:
            projected_subtotal += _money(item.dish.price) * item.quantity
    if not existing_new:
        projected_subtotal += _money(new_dish.price) * new_qty

    settings = get_settings()
    projected_total = _money(
        projected_subtotal
        + _money(settings.delivery_fee_inr)
        + _money(projected_subtotal * Decimal(str(settings.gst_rate)))
    )
    _check_budget(
        projected_total,
        eff_budget,
        profile_budget_inr=user.profile.default_budget_inr,
        cart_budget_inr=cart.active_budget_inr,
        request_budget_inr=max_budget_inr,
    )

    db.delete(old_item)
    cart.items.remove(old_item)
    if existing_new is not None:
        existing_new.quantity += new_qty
        db.add(existing_new)
    else:
        replacement = CartItem(cart_id=cart.id, dish_id=new_dish.id, quantity=new_qty)
        db.add(replacement)
        cart.items.append(replacement)
        cart.restaurant_id = new_rest.id

    _persist_request_constraints(cart, max_budget_inr=max_budget_inr)
    _bump_cart_and_invalidate(db, cart, "cart_item_replaced")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


def set_cart_budget(
    db: Session,
    user: User,
    max_budget_inr: int | None,
) -> CartResponse:
    """Explicitly update the cart-scoped hard budget (never overrides a stricter profile budget)."""
    if max_budget_inr is not None and max_budget_inr <= 0:
        raise GuardrailError(
            "INVALID_BUDGET",
            "Budget must be greater than zero.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if (
        max_budget_inr is not None
        and user.profile.default_budget_inr is not None
        and max_budget_inr > user.profile.default_budget_inr
    ):
        raise GuardrailError(
            "PROFILE_BUDGET_LIMIT",
            (
                f"Cannot raise cart budget to ₹{max_budget_inr} above your profile default budget "
                f"of ₹{user.profile.default_budget_inr}. Update your profile budget explicitly first."
            ),
            http_status=status.HTTP_400_BAD_REQUEST,
            details={
                "requested_budget_inr": max_budget_inr,
                "profile_default_budget_inr": user.profile.default_budget_inr,
            },
        )

    cart = _load_cart_with_items(db, user.id, for_update=True)
    cart.active_budget_inr = max_budget_inr
    _bump_cart_and_invalidate(db, cart, "cart_budget_updated")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


def clear_cart(db: Session, user: User) -> CartResponse:
    cart = _load_cart_with_items(db, user.id, for_update=True)
    for item in list(cart.items):
        db.delete(item)
    cart.items.clear()
    cart.restaurant_id = None
    # Note: clear request-scoped constraints when user explicitly empties cart
    cart.active_budget_inr = None
    cart.active_diet = None
    cart.active_allergens = []
    _bump_cart_and_invalidate(db, cart, "cart_cleared")
    db.commit()

    refreshed = _load_cart_with_items(db, user.id)
    return _build_cart_response(db, refreshed, user.profile)


# =========================================================================
# Preview, High-Value Approval & Order Placement (MCP-ready)
# =========================================================================

def preview_order(
    db: Session,
    user: User,
    *,
    delivery_address: str | None = None,
    delivery_city: str | None = None,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
    max_budget_inr: int | None = None,
    extra_diet: str | None = None,
    extra_allergens: list[str] | None = None,
) -> OrderPreviewResponse:
    """Create a short-lived, single-use confirmation token without placing an order."""
    if (delivery_lat is None) != (delivery_lng is None):
        raise GuardrailError(
            "INVALID_COORDINATES",
            "Both delivery_lat and delivery_lng must be supplied together.",
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    cart = _load_cart_with_items(db, user.id, for_update=True)
    if not cart.items or not cart.restaurant_id:
        raise GuardrailError(
            "EMPTY_CART",
            "Cannot preview an empty cart.",
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    eff_diet, eff_allergens, eff_budget = _effective_constraints(
        user.profile,
        cart,
        extra_diet=extra_diet,
        extra_allergens=extra_allergens,
        max_budget_inr=max_budget_inr,
    )

    # Revalidate every item & restaurant availability
    for item in cart.items:
        _assert_dish_and_restaurant_allowed(
            item.dish, restaurant, eff_diet, eff_allergens, item.dish_id
        )

    assert restaurant is not None
    pricing = _compute_pricing(cart.items)
    _check_budget(
        pricing.total_inr,
        eff_budget,
        profile_budget_inr=user.profile.default_budget_inr,
        cart_budget_inr=cart.active_budget_inr,
        request_budget_inr=max_budget_inr,
    )

    address = (delivery_address or user.profile.address or "").strip()
    if not address:
        raise GuardrailError(
            "MISSING_DELIVERY_ADDRESS",
            "A delivery address is required before previewing an order.",
            http_status=status.HTTP_400_BAD_REQUEST,
        )
    city = delivery_city or user.profile.city
    lat = delivery_lat if delivery_lat is not None else user.profile.lat
    lng = delivery_lng if delivery_lng is not None else user.profile.lng
    if lat is None or lng is None:
        centroid = CITY_CENTROIDS.get(city)
        if centroid is not None:
            lat, lng = centroid

    eta_min, dist_km, dist_src = _compute_cart_eta(
        restaurant,
        cart.items,
        user.profile,
        delivery_lat=lat,
        delivery_lng=lng,
        delivery_city=city,
    )
    assert eta_min is not None and dist_km is not None and dist_src is not None

    # Persist tightened request constraints if supplied during preview
    _persist_request_constraints(
        cart,
        max_budget_inr=max_budget_inr,
        extra_diet=extra_diet,
        extra_allergens=extra_allergens,
    )

    # Replace any older unused previews for this cart
    invalidate_open_confirmations(db, user.id, "superseded_by_new_preview", cart_id=cart.id)

    settings = get_settings()
    requires_hv = pricing.total_inr > _money(settings.high_value_order_confirm_inr)
    initial_state = (
        CONFIRMATION_STATE_AWAITING_HIGH_VALUE
        if requires_hv
        else CONFIRMATION_STATE_PREVIEWED
    )
    raw_confirmation_id = generate_opaque_token()
    now = _utcnow()
    expires_at = now + timedelta(minutes=settings.confirmation_expire_minutes)

    conf = OrderConfirmation(
        user_id=user.id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        token_hash=hash_token(raw_confirmation_id),
        cart_snapshot_hash=_cart_snapshot_hash(cart),
        profile_snapshot_hash=_profile_snapshot_hash(user.profile),
        cart_version=cart.version,
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        gst_inr=pricing.gst_inr,
        quoted_total_inr=pricing.total_inr,
        eta_minutes=eta_min,
        delivery_address=address,
        delivery_city=city,
        delivery_lat=lat,
        delivery_lng=lng,
        effective_diet=eff_diet,
        effective_allergens=eff_allergens,
        effective_budget_inr=eff_budget,
        confirmation_state=initial_state,
        requires_high_value_reconfirm=requires_hv,
        high_value_confirmed=False,
        is_used=False,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    next_step = (
        "Order exceeds ₹2,000. Call approve-high-value with exact expected_total_inr after "
        "obtaining a second explicit user approval, then call place_order with both tokens."
        if requires_hv
        else "Present summary to user and call place_order only after explicit confirmation."
    )

    return OrderPreviewResponse(
        confirmation_id=raw_confirmation_id,
        confirmation_state=initial_state,
        expires_at=expires_at,
        expires_in_seconds=settings.confirmation_expire_minutes * 60,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=_build_cart_item_responses(cart.items),
        pricing=pricing,
        eta_minutes=eta_min,
        eta_distance_km=dist_km,
        eta_distance_source=dist_src,
        delivery_address=address,
        delivery_city=city,
        effective_diet=eff_diet,
        effective_allergens=eff_allergens,
        effective_budget_inr=eff_budget,
        requires_high_value_reconfirm=requires_hv,
        high_value_threshold_inr=settings.high_value_order_confirm_inr,
        next_step=next_step,
    )


def _lock_and_validate_confirmation(
    db: Session, user: User, raw_confirmation_id: str
) -> OrderConfirmation:
    token_digest = hash_token(raw_confirmation_id.strip())
    conf = db.scalar(
        select(OrderConfirmation)
        .where(
            OrderConfirmation.token_hash == token_digest,
            OrderConfirmation.user_id == user.id,
        )
        .with_for_update()
    )
    if conf is None:
        raise GuardrailError(
            "CONFIRMATION_NOT_FOUND",
            "Order confirmation token is invalid or does not belong to this user.",
            http_status=status.HTTP_404_NOT_FOUND,
        )
    if conf.is_used or conf.confirmation_state == CONFIRMATION_STATE_USED:
        raise GuardrailError(
            "CONFIRMATION_ALREADY_USED",
            "This order confirmation has already been used.",
            http_status=status.HTTP_409_CONFLICT,
        )
    if conf.confirmation_state == CONFIRMATION_STATE_INVALIDATED:
        raise GuardrailError(
            "CONFIRMATION_INVALIDATED",
            f"This order confirmation was invalidated ({conf.invalidation_reason or 'changed state'}). Please preview again.",
            http_status=status.HTTP_409_CONFLICT,
        )
    if _ensure_aware(conf.expires_at) <= _utcnow():
        conf.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        conf.invalidation_reason = "expired"
        conf.invalidated_at = _utcnow()
        db.add(conf)
        db.commit()
        raise GuardrailError(
            "CONFIRMATION_EXPIRED",
            "This order confirmation has expired. Please preview your order again.",
            http_status=status.HTTP_410_GONE,
        )
    return conf


def approve_high_value_confirmation(
    db: Session,
    user: User,
    confirmation_id: str,
    expected_total_inr: Decimal,
) -> HighValueApprovalResponse:
    """Second distinct server-side approval stage required for orders > ₹2,000."""
    conf = _lock_and_validate_confirmation(db, user, confirmation_id)
    if not conf.requires_high_value_reconfirm:
        raise GuardrailError(
            "HIGH_VALUE_APPROVAL_NOT_REQUIRED",
            "This order does not exceed the high-value threshold.",
            http_status=status.HTTP_400_BAD_REQUEST,
        )
    if conf.confirmation_state != CONFIRMATION_STATE_AWAITING_HIGH_VALUE:
        raise GuardrailError(
            "INVALID_CONFIRMATION_STATE",
            f"Confirmation is in state '{conf.confirmation_state}' and cannot be approved again.",
            http_status=status.HTTP_409_CONFLICT,
        )
    if _money(expected_total_inr) != _money(conf.quoted_total_inr):
        raise GuardrailError(
            "TOTAL_MISMATCH",
            (
                f"Expected total ₹{_money(expected_total_inr)} does not match "
                f"quoted total ₹{_money(conf.quoted_total_inr)}."
            ),
            http_status=status.HTTP_409_CONFLICT,
        )

    # Confirm cart and profile still match the preview snapshot
    cart = _load_cart_with_items(db, user.id, for_update=True)
    if (
        conf.cart_id != cart.id
        or _cart_snapshot_hash(cart) != conf.cart_snapshot_hash
        or _profile_snapshot_hash(user.profile) != conf.profile_snapshot_hash
    ):
        conf.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        conf.invalidation_reason = "snapshot_mismatch"
        conf.invalidated_at = _utcnow()
        db.add(conf)
        db.commit()
        raise GuardrailError(
            "CONFIRMATION_INVALIDATED",
            "Cart or profile changed since preview. Please preview your order again.",
            http_status=status.HTTP_409_CONFLICT,
        )

    raw_approval_id = generate_opaque_token()
    now = _utcnow()
    conf.high_value_confirmed = True
    conf.high_value_approval_hash = hash_token(raw_approval_id)
    conf.high_value_confirmed_at = now
    conf.confirmation_state = CONFIRMATION_STATE_HIGH_VALUE_APPROVED
    db.add(conf)
    db.commit()

    return HighValueApprovalResponse(
        confirmation_id=confirmation_id,
        confirmation_state=conf.confirmation_state,
        high_value_approval_id=raw_approval_id,
        quoted_total_inr=_money(conf.quoted_total_inr),
        approved_at=now,
        expires_at=conf.expires_at,
        message=(
            "High-value order approved. Pass both confirmation_id and "
            "high_value_approval_id to place_order."
        ),
    )


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    *,
    high_value_approval_id: str | None = None,
) -> OrderResponse:
    """Atomically validate confirmation + constraints and create an order."""
    conf = _lock_and_validate_confirmation(db, user, confirmation_id)

    # Enforce separate server-side high-value approval stage (cannot spoof with a boolean)
    if conf.requires_high_value_reconfirm:
        if (
            conf.confirmation_state != CONFIRMATION_STATE_HIGH_VALUE_APPROVED
            or not conf.high_value_confirmed
            or not conf.high_value_approval_hash
        ):
            raise GuardrailError(
                "HIGH_VALUE_APPROVAL_REQUIRED",
                (
                    f"Orders above ₹{get_settings().high_value_order_confirm_inr} require "
                    "a separate high-value approval step before placement."
                ),
                http_status=status.HTTP_409_CONFLICT,
            )
        if not high_value_approval_id or hash_token(high_value_approval_id.strip()) != conf.high_value_approval_hash:
            raise GuardrailError(
                "INVALID_HIGH_VALUE_APPROVAL",
                "Missing or invalid high_value_approval_id for this high-value order.",
                http_status=status.HTTP_409_CONFLICT,
            )

    cart = _load_cart_with_items(db, user.id, for_update=True)
    if (
        not cart.items
        or not cart.restaurant_id
        or conf.cart_id != cart.id
        or _cart_snapshot_hash(cart) != conf.cart_snapshot_hash
    ):
        conf.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        conf.invalidation_reason = "cart_changed_before_placement"
        conf.invalidated_at = _utcnow()
        db.add(conf)
        db.commit()
        raise GuardrailError(
            "CONFIRMATION_INVALIDATED",
            "Cart changed since preview. Please preview your order again.",
            http_status=status.HTTP_409_CONFLICT,
        )

    if _profile_snapshot_hash(user.profile) != conf.profile_snapshot_hash:
        conf.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        conf.invalidation_reason = "profile_changed_before_placement"
        conf.invalidated_at = _utcnow()
        db.add(conf)
        db.commit()
        raise GuardrailError(
            "CONFIRMATION_INVALIDATED",
            "Profile changed since preview. Please preview your order again.",
            http_status=status.HTTP_409_CONFLICT,
        )

    # Revalidate live restaurant open status, diet, allergens, pricing, and budget
    restaurant = db.get(Restaurant, cart.restaurant_id)
    eff_diet, eff_allergens, eff_budget = _effective_constraints(
        user.profile,
        cart,
        extra_diet=conf.effective_diet,
        extra_allergens=list(conf.effective_allergens or []),
        max_budget_inr=conf.effective_budget_inr,
    )
    for item in cart.items:
        _assert_dish_and_restaurant_allowed(
            item.dish, restaurant, eff_diet, eff_allergens, item.dish_id
        )

    assert restaurant is not None
    pricing = _compute_pricing(cart.items)
    if pricing.total_inr != _money(conf.quoted_total_inr):
        conf.confirmation_state = CONFIRMATION_STATE_INVALIDATED
        conf.invalidation_reason = "price_changed_before_placement"
        conf.invalidated_at = _utcnow()
        db.add(conf)
        db.commit()
        raise GuardrailError(
            "PRICE_CHANGED",
            "Dish prices changed since preview. Please preview your order again.",
            http_status=status.HTTP_409_CONFLICT,
        )
    _check_budget(
        pricing.total_inr,
        eff_budget,
        profile_budget_inr=user.profile.default_budget_inr,
        cart_budget_inr=cart.active_budget_inr,
        request_budget_inr=conf.effective_budget_inr,
    )

    now = _utcnow()
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        status=ORDER_STATUS_PLACED,
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        gst_inr=pricing.gst_inr,
        total_inr=pricing.total_inr,
        eta_minutes=conf.eta_minutes,
        delivery_address=conf.delivery_address,
        delivery_city=conf.delivery_city,
        delivery_lat=conf.delivery_lat,
        delivery_lng=conf.delivery_lng,
        high_value_reconfirmed=bool(conf.high_value_confirmed),
        placed_at=now,
    )
    for item in sorted(cart.items, key=lambda i: i.dish_id):
        line_total = int(item.dish.price) * item.quantity
        order.items.append(
            OrderItem(
                dish_id=item.dish.id,
                dish_name_snapshot=item.dish.name,
                unit_price_inr=int(item.dish.price),
                quantity=item.quantity,
                line_total_inr=line_total,
                veg_type_snapshot=item.dish.veg_type,
                jain_friendly_snapshot=bool(item.dish.jain_friendly),
                allergens_snapshot=list(item.dish.allergens or []),
            )
        )

    db.add(order)
    db.flush()

    conf.is_used = True
    conf.confirmation_state = CONFIRMATION_STATE_USED
    conf.confirmed_at = now
    conf.order_id = order.id
    db.add(conf)

    # Clear cart atomically inside the same transaction
    for old_item in list(cart.items):
        db.delete(old_item)
    cart.items.clear()
    cart.restaurant_id = None
    cart.active_budget_inr = None
    cart.active_diet = None
    cart.active_allergens = []
    cart.version += 1
    db.add(cart)

    db.commit()
    db.refresh(order)
    return _build_order_response(order, restaurant.name)


# =========================================================================
# Order Tracking, Listing & Cancellation (MCP-ready)
# =========================================================================

def _build_order_response(order: Order, restaurant_name: str | None) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant_name,
        status=order.status,
        subtotal_inr=_money(order.subtotal_inr),
        delivery_fee_inr=_money(order.delivery_fee_inr),
        gst_inr=_money(order.gst_inr),
        total_inr=_money(order.total_inr),
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        high_value_reconfirmed=order.high_value_reconfirmed,
        can_cancel=is_order_cancellable(order),
        cancellation_reason=order.cancellation_reason,
        timeline=OrderTimelineResponse(
            placed_at=order.placed_at,
            accepted_at=order.accepted_at,
            preparing_at=order.preparing_at,
            out_for_delivery_at=order.out_for_delivery_at,
            delivered_at=order.delivered_at,
            cancelled_at=order.cancelled_at,
        ),
        items=[
            OrderItemResponse(
                dish_id=i.dish_id,
                dish_name=i.dish_name_snapshot,
                quantity=i.quantity,
                unit_price_inr=_money(i.unit_price_inr),
                line_total_inr=_money(i.line_total_inr),
                veg_type=i.veg_type_snapshot,
                jain_friendly=i.jain_friendly_snapshot,
                allergens=list(i.allergens_snapshot or []),
            )
            for i in order.items
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def list_orders(db: Session, user: User) -> OrderListResponse:
    orders = list(
        db.scalars(
            select(Order)
            .options(joinedload(Order.items))
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc())
        )
        .unique()
        .all()
    )
    items: list[OrderResponse] = []
    for order in orders:
        sync_order_lifecycle(db, order)
        rest = db.get(Restaurant, order.restaurant_id)
        items.append(_build_order_response(order, rest.name if rest else None))
    return OrderListResponse(total=len(items), items=items)


def track_order(db: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    order = db.scalar(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.id == order_id, Order.user_id == user.id)
    )
    if order is None:
        raise GuardrailError(
            "ORDER_NOT_FOUND",
            "Order not found.",
            http_status=status.HTTP_404_NOT_FOUND,
        )
    sync_order_lifecycle(db, order)
    rest = db.get(Restaurant, order.restaurant_id)
    return _build_order_response(order, rest.name if rest else None)


def cancel_order(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    *,
    reason: str | None = None,
) -> OrderResponse:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user.id)
        .with_for_update()
    )
    if order is None:
        raise GuardrailError(
            "ORDER_NOT_FOUND",
            "Order not found.",
            http_status=status.HTTP_404_NOT_FOUND,
        )
    db.refresh(order, attribute_names=["items"])
    sync_order_lifecycle(db, order, commit=False)
    if not is_order_cancellable(order):
        raise GuardrailError(
            "ORDER_NOT_CANCELLABLE",
            f"Order in status '{order.status}' can no longer be cancelled.",
            http_status=status.HTTP_409_CONFLICT,
            details={"status": order.status},
        )
    from backend.app.core.constants import ORDER_STATUS_CANCELLED

    transition_order_status(
        db, order, ORDER_STATUS_CANCELLED, reason=reason, commit=True
    )
    rest = db.get(Restaurant, order.restaurant_id)
    return _build_order_response(order, rest.name if rest else None)
