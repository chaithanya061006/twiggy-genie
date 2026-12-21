"""Strict, non-overridable dietary and allergen safety enforcement."""

from __future__ import annotations

from backend.app.core.constants import (
    ALLOWED_VEG_TYPES_BY_DIET,
    normalize_allergens,
    normalize_diet,
    strictest_diet,
)
from backend.app.models.catalog import Dish
from backend.app.models.user import UserProfile


def resolve_effective_diet(
    profile: UserProfile | None, requested_diet: str | None
) -> str | None:
    """Enforce the strictest diet between profile and request (no weakening allowed)."""
    req = normalize_diet(requested_diet) if requested_diet else None
    prof = normalize_diet(profile.diet) if profile and profile.diet else None
    return strictest_diet(prof, req)


def resolve_effective_allergens(
    profile: UserProfile | None, requested_allergens: list[str] | None
) -> list[str]:
    """Always union profile allergens with requested exclusions (no removal allowed)."""
    merged: set[str] = set()
    if profile and profile.allergens:
        merged.update(normalize_allergens(list(profile.allergens)))
    if requested_allergens:
        merged.update(normalize_allergens(requested_allergens))
    return sorted(merged)


def dish_matches_diet(dish: Dish, effective_diet: str | None) -> bool:
    if effective_diet is None:
        return True
    if effective_diet == "jain":
        return bool(dish.jain_friendly) and dish.veg_type == "veg"
    allowed = ALLOWED_VEG_TYPES_BY_DIET[effective_diet]
    return dish.veg_type in allowed


def dish_has_blocked_allergen(dish: Dish, blocked_allergens: list[str]) -> list[str]:
    """Return sorted list of conflicting allergens (empty list means safe)."""
    if not blocked_allergens:
        return []
    dish_allergens = {a.strip().lower() for a in (dish.allergens or [])}
    return sorted(dish_allergens.intersection(blocked_allergens))


def check_dish_safety(
    dish: Dish,
    effective_diet: str | None,
    blocked_allergens: list[str],
) -> tuple[bool, list[str]]:
    """Return (is_safe, violation_reasons). Hard-block semantics: no overrides."""
    reasons: list[str] = []
    if not dish_matches_diet(dish, effective_diet):
        reasons.append(
            f"Diet violation: dish '{dish.id}' ({dish.veg_type}, jain_friendly={dish.jain_friendly}) "
            f"is incompatible with '{effective_diet}' diet."
        )
    conflicts = dish_has_blocked_allergen(dish, blocked_allergens)
    if conflicts:
        reasons.append(
            f"Allergen violation: dish '{dish.id}' contains blocked allergen(s): "
            f"{', '.join(conflicts)}."
        )
    return len(reasons) == 0, reasons
