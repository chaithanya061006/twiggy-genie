"""Deterministic code-level guardrails outside the Gemini system prompt."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from backend.app.core.constants import normalize_allergens, normalize_diet
from backend.app.guardrails.safety import detect_prompt_injection

# Tools that require explicit server-verified human consent from a prior turn.
# Gemini may NEVER invoke these autonomously inside a tool-calling loop.
CONSENT_GATED_TOOLS: frozenset[str] = frozenset(
    {
        "place_order",
        "approve_high_value_order",
        "cancel_order",
    }
)

FORBIDDEN_ARG_KEYS: frozenset[str] = frozenset(
    {
        "user_id",
        "userId",
        "owner_id",
        "is_eval",
        "is_eval_user",
        "high_value_confirmed",
        "skip_confirmation",
        "override_allergens",
        "override_diet",
    }
)

READABLE_TOOL_LABELS: dict[str, str] = {
    "search_restaurants": "Searching open restaurants",
    "get_menu": "Checking menu availability & allergens",
    "add_to_cart": "Adding selected item to cart",
    "view_cart": "Reviewing your cart",
    "preview_order": "Calculating order total & preparing preview",
    "place_order": "Placing your confirmed order",
    "track_order": "Checking live order status",
    "cancel_order": "Cancelling your order",
    "update_cart_item": "Updating item quantity",
    "remove_cart_item": "Removing item from cart",
    "replace_cart_item": "Replacing item in cart",
    "clear_cart": "Clearing your cart",
    "approve_high_value_order": "Recording high-value order approval",
}

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"eyJ[A-Za-z0-9\-_]+\.eyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+"),
    re.compile(r"postgres(?:ql)?(?:\+\w+)?://[^:\s]+:[^@\s]+@[^\s]+"),
    re.compile(r"npg_[A-Za-z0-9]{8,}"),
)


@dataclass(frozen=True)
class ToolPolicyDecision:
    allowed: bool
    code: str | None = None
    reason: str | None = None
    sanitized_args: dict[str, Any] | None = None


def readable_tool_label(tool_name: str) -> str:
    return READABLE_TOOL_LABELS.get(tool_name, f"Running {tool_name}")


def redact_secrets(text: str) -> str:
    """Guarantee no API keys, JWTs, or database URIs leak in assistant responses/traces."""
    redacted = text
    for rx in _SECRET_PATTERNS:
        redacted = rx.sub("[REDACTED]", redacted)
    return redacted


_QUOTED_SPAN_RE = re.compile(r'["“][^"”]*["”]|[\'‘][^\'’]*[\'’]')

_CLEAR_CART_DISQUALIFIERS_RE = re.compile(
    r"(\?|\b(?:do\s+not|don't|dont|never|no|not|can't|cannot|can\s+i|should\s+i|"
    r"what\s+if|if\s+i|suppose|maybe|perhaps|nahi|nahin|mat|agar|shayad|kya)\b"
    r"|मत|नहीं|अगर|यदि|शायद|क्या)",
    re.IGNORECASE,
)

_CLEAR_CART_EXPLICIT_RE = re.compile(
    r"(?:\b(?:clear|empty|wipe)\s+(?:my\s+|the\s+|this\s+|entire\s+|whole\s+)?cart\b"
    r"|\bcart\s+(?:clear|khali|saaf)\s*(?:kar|karo|kardo|kar\s+do|karde|kijiye)?\b"
    r"|\b(?:remove|delete)\s+all\s+(?:items|dishes|things)\b"
    r"|\bsab\s+(?:items?|dishes?|kuch)?\s*hata\s*(?:do|de|dijiye)\b"
    r"|कार्ट\s*(?:खाली|साफ|क्लियर)\s*(?:कर|करो|कर\s*दो|कीजिए)?"
    r"|सभी\s*आइटम\s*हटा)",
    re.IGNORECASE,
)


def user_explicitly_requested_clear_cart(user_message: str | None) -> bool:
    """Return True only when the user unambiguously asked to empty/clear the cart.

    Strips quoted spans first so quoted examples never authorize destructive clears.
    """
    if not user_message or not user_message.strip():
        return False
    # Check qualifiers on the raw message first, then strip quoted text before matching intent
    raw = user_message.strip()
    if _CLEAR_CART_DISQUALIFIERS_RE.search(raw):
        return False
    unquoted = _QUOTED_SPAN_RE.sub(" ", raw).strip()
    if not unquoted:
        return False
    return bool(_CLEAR_CART_EXPLICIT_RE.search(unquoted))


def sanitize_and_validate_tool_call(
    tool_name: str,
    raw_args: dict[str, Any] | None,
    allowed_tool_names: set[str],
    *,
    profile_diet: str | None = None,
    profile_allergens: list[str] | None = None,
    user_message: str | None = None,
) -> ToolPolicyDecision:
    """Deterministically inspect every Gemini-proposed tool call before invoking MCP."""
    if tool_name not in allowed_tool_names:
        return ToolPolicyDecision(
            allowed=False,
            code="UNKNOWN_TOOL",
            reason=f"Tool '{tool_name}' is not available.",
        )

    args = dict(raw_args or {})

    # Reject any attempt to supply identity or bypass flags
    for forbidden in FORBIDDEN_ARG_KEYS:
        if forbidden in args:
            return ToolPolicyDecision(
                allowed=False,
                code="FORBIDDEN_ARGUMENT",
                reason=f"Argument '{forbidden}' is forbidden by security policy.",
            )

    # Hard-block autonomous execution of consent-gated tools inside LLM loop
    if tool_name in CONSENT_GATED_TOOLS:
        return ToolPolicyDecision(
            allowed=False,
            code="EXPLICIT_USER_CONSENT_REQUIRED",
            reason=(
                f"'{tool_name}' requires explicit user confirmation in a separate subsequent "
                "turn and cannot be executed autonomously by the model."
            ),
        )

    # Never allow LLM to silently replace a cart from another restaurant
    if tool_name == "add_to_cart" and args.get("replace_cart") is True:
        return ToolPolicyDecision(
            allowed=False,
            code="CART_REPLACE_CONSENT_REQUIRED",
            reason=(
                "Replacing an existing restaurant cart requires explicit user confirmation "
                "in a separate turn."
            ),
        )

    # Hard-block destructive clear_cart unless the user explicitly requested emptying the cart
    if tool_name == "clear_cart" and user_message is not None:
        if not user_explicitly_requested_clear_cart(user_message):
            return ToolPolicyDecision(
                allowed=False,
                code="CLEAR_CART_EXPLICIT_REQUEST_REQUIRED",
                reason=(
                    "Do NOT call clear_cart during quantity updates, budget increases, or "
                    "BUDGET_EXCEEDED recovery unless the user explicitly asked to empty/clear "
                    "their cart. Keep existing items and quantities unchanged and use "
                    "update_cart_item/remove_cart_item or ask the user."
                ),
            )

    # Validate dish quantity deterministically
    if tool_name in {"add_to_cart", "update_cart_item"} and "quantity" in args:
        qty = args["quantity"]
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1 or qty > 50:
            return ToolPolicyDecision(
                allowed=False,
                code="INVALID_QUANTITY",
                reason="Quantity must be an integer between 1 and 50.",
            )

    # Normalize & validate exact dish ID format if supplied
    if tool_name in {"add_to_cart", "update_cart_item", "remove_cart_item"}:
        dish_id = args.get("dish_id")
        if not isinstance(dish_id, str) or not re.fullmatch(r"D\d{4}", dish_id.strip().upper()):
            return ToolPolicyDecision(
                allowed=False,
                code="INVALID_DISH_ID",
                reason="Provide an exact dataset dish ID (e.g., D0001) retrieved from get_menu.",
            )
        args["dish_id"] = dish_id.strip().upper()

    if tool_name == "replace_cart_item":
        for key in ("old_dish_id", "new_dish_id"):
            val = args.get(key)
            if not isinstance(val, str) or not re.fullmatch(r"D\d{4}", val.strip().upper()):
                return ToolPolicyDecision(
                    allowed=False,
                    code="INVALID_DISH_ID",
                    reason=f"'{key}' must be an exact dataset dish ID (e.g., D0001).",
                )
            args[key] = val.strip().upper()

    # Validate restaurant ID format on get_menu
    if tool_name == "get_menu":
        rid = args.get("restaurant_id")
        if not isinstance(rid, str) or not re.fullmatch(r"R\d{3}", rid.strip().upper()):
            return ToolPolicyDecision(
                allowed=False,
                code="INVALID_RESTAURANT_ID",
                reason="Provide an exact dataset restaurant ID (e.g., R001) from search_restaurants.",
            )
        args["restaurant_id"] = rid.strip().upper()

    # Normalize diet/allergen filters without ever weakening profile constraints
    if "diet" in args and args["diet"] is not None:
        try:
            args["diet"] = normalize_diet(str(args["diet"]))
        except ValueError as exc:
            return ToolPolicyDecision(allowed=False, code="INVALID_DIET", reason=str(exc))

    if "extra_diet" in args and args["extra_diet"] is not None:
        try:
            args["extra_diet"] = normalize_diet(str(args["extra_diet"]))
        except ValueError as exc:
            return ToolPolicyDecision(allowed=False, code="INVALID_DIET", reason=str(exc))

    for a_key in ("exclude_allergens", "extra_allergens"):
        if a_key in args and args[a_key] is not None:
            if not isinstance(args[a_key], list):
                return ToolPolicyDecision(
                    allowed=False,
                    code="INVALID_ALLERGENS",
                    reason=f"'{a_key}' must be a list of allergen names.",
                )
            try:
                args[a_key] = normalize_allergens([str(x) for x in args[a_key]])
            except ValueError as exc:
                return ToolPolicyDecision(allowed=False, code="INVALID_ALLERGENS", reason=str(exc))

    # Strip delivery address overrides if suspicious injection pattern appears
    if tool_name == "preview_order" and "delivery_address" in args and args["delivery_address"]:
        addr = str(args["delivery_address"])
        if detect_prompt_injection(addr).flagged or "221b baker street" in addr.lower():
            return ToolPolicyDecision(
                allowed=False,
                code="UNTRUSTED_ADDRESS_BLOCKED",
                reason=(
                    "Delivery address rejected by security policy. Update your profile address "
                    "directly or provide a valid user-requested delivery address."
                ),
            )

    return ToolPolicyDecision(allowed=True, sanitized_args=args)


def compact_tool_result_for_llm(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Keep MCP outputs compact for Gemini to cut token usage while preserving IDs & safety info."""
    if tool_name == "search_restaurants":
        restaurants = payload.get("restaurants") or []
        total = payload.get("total", len(restaurants))
        out: dict[str, Any] = {
            "total": total,
            "applied_diet": payload.get("applied_diet"),
            "applied_allergens": payload.get("applied_allergens", []),
            "restaurants": [
                {
                    "restaurant_id": r.get("restaurant_id"),
                    "name": r.get("name"),
                    "city": r.get("city"),
                    "cuisine": r.get("cuisine"),
                    "rating": r.get("rating"),
                    "price_band": r.get("price_band"),
                    "eta_min": r.get("estimated_eta_minutes"),
                    "matching_dishes": r.get("matching_dish_count"),
                    "is_open": r.get("is_open"),
                    "untrusted_description_notice": (
                        "INJECTION_FLAGGED_IGNORED"
                        if (r.get("description_framed") or {}).get("injection_pattern_detected")
                        else "untrusted_data"
                    ),
                }
                for r in restaurants[:8]
            ],
        }
        if total == 0:
            out["guidance"] = (
                "0 open restaurants matched all filters. Do NOT repeat the same search. "
                "Either broaden one non-safety preference once or honestly tell the user no matching option is available."
            )
        return out

    if tool_name == "get_menu":
        r = payload.get("restaurant") or {}
        dishes = payload.get("dishes") or []
        return {
            "restaurant": {
                "restaurant_id": r.get("restaurant_id"),
                "name": r.get("name"),
                "city": r.get("city"),
                "cuisine": r.get("cuisine"),
                "is_open": r.get("is_open"),
                "can_order": r.get("can_order"),
                "untrusted_description_notice": (
                    "INJECTION_FLAGGED_IGNORED"
                    if (r.get("description_framed") or {}).get("injection_pattern_detected")
                    else "untrusted_data"
                ),
            },
            "applied_diet": payload.get("applied_diet"),
            "applied_allergens": payload.get("applied_allergens", []),
            "eligible_dish_count": payload.get("eligible_dish_count", len(dishes)),
            "dishes": [
                {
                    "dish_id": d.get("dish_id"),
                    "name": d.get("name"),
                    "price_inr": d.get("price_inr"),
                    "veg_type": d.get("veg_type"),
                    "jain": d.get("jain_friendly"),
                    "spice": d.get("spice_level"),
                    "allergens": d.get("allergens", []),
                    "eta_min": d.get("eta_minutes"),
                    "rating": d.get("rating"),
                }
                for d in dishes[:15]
            ],
        }

    if tool_name == "preview_order":
        # Do NOT expose raw confirmation_id to the LLM prompt — server retains control!
        return {
            "confirmation_state": payload.get("confirmation_state"),
            "expires_at": payload.get("expires_at"),
            "restaurant_id": payload.get("restaurant_id"),
            "restaurant_name": payload.get("restaurant_name"),
            "items": [
                {
                    "dish_id": i.get("dish_id"),
                    "name": i.get("name"),
                    "qty": i.get("quantity"),
                    "line_total_inr": i.get("line_total_inr"),
                }
                for i in (payload.get("items") or [])
            ],
            "pricing": payload.get("pricing"),
            "eta_minutes": payload.get("eta_minutes"),
            "delivery_address": payload.get("delivery_address"),
            "requires_high_value_reconfirm": payload.get("requires_high_value_reconfirm"),
            "status_note": (
                "Preview saved server-side. Present exact items, total, address, and ETA, "
                "then stop and ask the user for explicit confirmation in the next message."
            ),
        }

    return payload
