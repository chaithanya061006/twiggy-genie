"""G2: Past-order preference memory derived strictly from authenticated user's real orders.

Principles:
- Strictly scoped to `user.id` (zero cross-user access).
- Excludes CANCELLED orders and respects `preference_memory_cleared_at` / `preference_memory_enabled`.
- Never invents order history for new users.
- Provides compact factual summaries only — remembered dishes MUST still be revalidated
  against live availability, diet, allergens, budget, and prices via MCP before cart/checkout.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.constants import ORDER_STATUS_CANCELLED
from backend.app.models.agent import Conversation
from backend.app.models.catalog import Restaurant
from backend.app.models.commerce import Order
from backend.app.models.user import User


def compute_order_preferences_from_orders(
    orders: list[Any],
    *,
    enabled: bool = True,
    cleared_at: datetime | None = None,
    restaurant_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Pure function summarizing real Order-like objects into verified preference memory."""
    if not enabled:
        return {
            "enabled": False,
            "has_history": False,
            "order_count": 0,
            "cleared_at": cleared_at.isoformat() if cleared_at else None,
            "frequently_ordered_dishes": [],
            "favourite_restaurants": [],
            "typical_spending_range_inr": None,
            "recently_ordered_meals": [],
        }

    eligible: list[Any] = []
    for o in orders:
        if getattr(o, "status", None) == ORDER_STATUS_CANCELLED:
            continue
        placed = getattr(o, "placed_at", None)
        if cleared_at is not None and placed is not None:
            p_utc = placed if placed.tzinfo is not None else placed.replace(tzinfo=timezone.utc)
            c_utc = cleared_at if cleared_at.tzinfo is not None else cleared_at.replace(tzinfo=timezone.utc)
            if p_utc < c_utc:
                continue
        eligible.append(o)

    eligible.sort(
        key=lambda x: getattr(x, "placed_at", datetime.min.replace(tzinfo=timezone.utc)),
        reverse=True,
    )

    if not eligible:
        return {
            "enabled": True,
            "has_history": False,
            "order_count": 0,
            "cleared_at": cleared_at.isoformat() if cleared_at else None,
            "frequently_ordered_dishes": [],
            "favourite_restaurants": [],
            "typical_spending_range_inr": None,
            "recently_ordered_meals": [],
        }

    dish_counts: Counter[str] = Counter()
    dish_qtys: dict[str, list[int]] = defaultdict(list)
    dish_meta: dict[str, dict[str, Any]] = {}
    rest_counts: Counter[str] = Counter()
    rest_names: dict[str, str] = {}
    totals: list[Decimal] = []

    name_lookup = restaurant_names or {}
    for o in eligible:
        rid = str(getattr(o, "restaurant_id", "") or "")
        rname = str(
            name_lookup.get(rid)
            or getattr(o, "restaurant_name_snapshot", "")
            or rid
        )
        if rid:
            rest_counts[rid] += 1
            rest_names[rid] = rname
        total_val = getattr(o, "total_inr", None)
        if total_val is not None:
            totals.append(Decimal(str(total_val)))

        for it in list(getattr(o, "items", None) or []):
            did = str(getattr(it, "dish_id", "") or "")
            if not did:
                continue
            qty = int(getattr(it, "quantity", 1) or 1)
            dish_counts[did] += 1
            dish_qtys[did].append(qty)
            if did not in dish_meta:
                dish_meta[did] = {
                    "dish_id": did,
                    "name": str(getattr(it, "dish_name_snapshot", "") or did),
                    "restaurant_id": rid,
                    "restaurant_name": rname,
                    "last_price_inr": str(getattr(it, "unit_price_inr", "0")),
                }

    top_dishes = []
    for did, count in dish_counts.most_common(5):
        qtys = dish_qtys[did]
        typical_qty = max(1, round(sum(qtys) / len(qtys)))
        top_dishes.append(
            {
                **dish_meta[did],
                "order_count": count,
                "typical_quantity": typical_qty,
            }
        )

    fav_restaurants = [
        {"restaurant_id": rid, "name": rest_names[rid], "order_count": count}
        for rid, count in rest_counts.most_common(3)
    ]

    spend_range = None
    if totals:
        avg_val = sum(totals) / Decimal(len(totals))
        spend_range = {
            "min_inr": f"{min(totals):.2f}",
            "max_inr": f"{max(totals):.2f}",
            "avg_inr": f"{avg_val:.2f}",
        }

    recent_meals = []
    for o in eligible[:3]:
        placed = getattr(o, "placed_at", None)
        recent_meals.append(
            {
                "order_id": str(getattr(o, "id", "")),
                "restaurant_id": str(getattr(o, "restaurant_id", "")),
                "restaurant_name": str(
                    name_lookup.get(str(getattr(o, "restaurant_id", "")))
                    or getattr(o, "restaurant_name_snapshot", "")
                    or getattr(o, "restaurant_id", "")
                ),
                "total_inr": f"{Decimal(str(getattr(o, 'total_inr', 0))):.2f}",
                "status": str(getattr(o, "status", "")),
                "placed_at": placed.isoformat() if placed else None,
                "items": [
                    {
                        "dish_id": str(getattr(it, "dish_id", "")),
                        "name": str(getattr(it, "dish_name_snapshot", "") or getattr(it, "dish_id", "")),
                        "quantity": int(getattr(it, "quantity", 1) or 1),
                    }
                    for it in list(getattr(o, "items", None) or [])
                ],
            }
        )

    return {
        "enabled": True,
        "has_history": True,
        "order_count": len(eligible),
        "cleared_at": cleared_at.isoformat() if cleared_at else None,
        "frequently_ordered_dishes": top_dishes,
        "favourite_restaurants": fav_restaurants,
        "typical_spending_range_inr": spend_range,
        "recently_ordered_meals": recent_meals,
    }


def get_user_past_order_preferences(db: Session, user: User) -> dict[str, Any]:
    """Load strictly the authenticated user's past orders and derive preference memory."""
    profile = user.profile
    enabled = bool(getattr(profile, "preference_memory_enabled", True))
    cleared_at = getattr(profile, "preference_memory_cleared_at", None)
    if not enabled:
        return compute_order_preferences_from_orders([], enabled=False, cleared_at=cleared_at)

    stmt = (
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(20)
    )
    orders = list(db.scalars(stmt).unique().all())
    if not orders:
        return compute_order_preferences_from_orders([], enabled=enabled, cleared_at=cleared_at)
    rids = {str(o.restaurant_id) for o in orders if o.restaurant_id}
    rest_names: dict[str, str] = {}
    if rids:
        rows = db.execute(select(Restaurant.id, Restaurant.name).where(Restaurant.id.in_(rids))).all()
        rest_names = {str(r_id): str(r_name) for r_id, r_name in rows}
    return compute_order_preferences_from_orders(
        orders, enabled=enabled, cleared_at=cleared_at, restaurant_names=rest_names
    )


def set_preference_memory_enabled(db: Session, user: User, enabled: bool) -> dict[str, Any]:
    user.profile.preference_memory_enabled = bool(enabled)
    db.add(user.profile)
    db.commit()
    db.refresh(user.profile)
    return get_user_past_order_preferences(db, user)


def clear_preference_memory(db: Session, user: User) -> dict[str, Any]:
    """Reset learned memory timestamp + clear conversation preference cues WITHOUT deleting orders."""
    now = datetime.now(timezone.utc)
    user.profile.preference_memory_cleared_at = now
    db.add(user.profile)

    convs = list(db.scalars(select(Conversation).where(Conversation.user_id == user.id)).all())
    for c in convs:
        c.preferences_json = {}
        db.add(c)
    db.commit()
    db.refresh(user.profile)
    return get_user_past_order_preferences(db, user)
