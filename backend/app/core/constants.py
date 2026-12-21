"""Domain constants, enums, and dataset-derived geographic defaults."""

from typing import Literal

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]

DIET_TYPES: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
VEG_TYPES: tuple[str, ...] = ("veg", "egg", "nonveg")

# Strictness order from most restrictive to least restrictive (higher = stricter)
DIET_STRICTNESS: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

# Allowed dish veg_type values per user diet preference
ALLOWED_VEG_TYPES_BY_DIET: dict[str, frozenset[str]] = {
    "jain": frozenset({"veg"}),
    "veg": frozenset({"veg"}),
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}

KNOWN_ALLERGENS: frozenset[str] = frozenset(
    {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
)

ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "eggs": "egg",
    "milk": "dairy",
    "lactose": "dairy",
    "nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "soya": "soy",
    "soybean": "soy",
    "wheat": "gluten",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
}

DATASET_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
)

CITY_CANONICAL: dict[str, str] = {city.lower(): city for city in DATASET_CITIES}

# Approximate city centroids derived from restaurants.json bounding boxes
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9715, 77.5877),
    "Mumbai": (19.0707, 72.8796),
    "Delhi": (28.6182, 77.2077),
    "Hyderabad": (17.3915, 78.4870),
    "Pune": (18.5212, 73.8662),
    "Chennai": (13.0813, 80.2822),
}

# Exact required order lifecycle states (uppercase)
ORDER_STATUS_PLACED = "PLACED"
ORDER_STATUS_ACCEPTED = "ACCEPTED"
ORDER_STATUS_PREPARING = "PREPARING"
ORDER_STATUS_OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
ORDER_STATUS_DELIVERED = "DELIVERED"
ORDER_STATUS_CANCELLED = "CANCELLED"

ORDER_LIFECYCLE_SEQUENCE: tuple[str, ...] = (
    ORDER_STATUS_PLACED,
    ORDER_STATUS_ACCEPTED,
    ORDER_STATUS_PREPARING,
    ORDER_STATUS_OUT_FOR_DELIVERY,
    ORDER_STATUS_DELIVERED,
)

# Strictly allowed forward state transitions (prevents invalid or backward moves)
ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    ORDER_STATUS_PLACED: frozenset({ORDER_STATUS_ACCEPTED, ORDER_STATUS_CANCELLED}),
    ORDER_STATUS_ACCEPTED: frozenset({ORDER_STATUS_PREPARING, ORDER_STATUS_CANCELLED}),
    ORDER_STATUS_PREPARING: frozenset({ORDER_STATUS_OUT_FOR_DELIVERY}),
    ORDER_STATUS_OUT_FOR_DELIVERY: frozenset({ORDER_STATUS_DELIVERED}),
    ORDER_STATUS_DELIVERED: frozenset(),
    ORDER_STATUS_CANCELLED: frozenset(),
}

# Cancellation is allowed only before food preparation starts
CANCELLABLE_ORDER_STATUSES: frozenset[str] = frozenset(
    {ORDER_STATUS_PLACED, ORDER_STATUS_ACCEPTED}
)

# Server-side confirmation state machine
CONFIRMATION_STATE_PREVIEWED = "PREVIEWED"
CONFIRMATION_STATE_AWAITING_HIGH_VALUE = "AWAITING_HIGH_VALUE_APPROVAL"
CONFIRMATION_STATE_HIGH_VALUE_APPROVED = "HIGH_VALUE_APPROVED"
CONFIRMATION_STATE_INVALIDATED = "INVALIDATED"
CONFIRMATION_STATE_USED = "USED"


def normalize_diet(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in DIET_TYPES:
        raise ValueError(
            f"Invalid diet '{value}'. Must be one of: {', '.join(DIET_TYPES)}."
        )
    return cleaned


def normalize_city(value: str) -> str:
    cleaned = value.strip().lower()
    canonical = CITY_CANONICAL.get(cleaned)
    if canonical is None:
        raise ValueError(
            f"Unsupported city '{value}'. Must be one of: {', '.join(DATASET_CITIES)}."
        )
    return canonical


def normalize_allergens(values: list[str] | None) -> list[str]:
    if not values:
        return []
    normalized: set[str] = set()
    unknown: list[str] = []
    for raw in values:
        item = raw.strip().lower()
        if not item:
            continue
        item = ALLERGEN_ALIASES.get(item, item)
        if item not in KNOWN_ALLERGENS:
            unknown.append(raw)
        else:
            normalized.add(item)
    if unknown:
        raise ValueError(
            f"Unknown allergen(s): {', '.join(unknown)}. "
            f"Supported allergens: {', '.join(sorted(KNOWN_ALLERGENS))}."
        )
    return sorted(normalized)


def strictest_diet(diet_a: str | None, diet_b: str | None) -> str | None:
    """Return the more restrictive of two diets (no weakening allowed)."""
    if diet_a is None:
        return diet_b
    if diet_b is None:
        return diet_a
    return diet_a if DIET_STRICTNESS[diet_a] >= DIET_STRICTNESS[diet_b] else diet_b
