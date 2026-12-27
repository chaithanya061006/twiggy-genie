"""Deterministic server-controlled human consent classifier (English, Hindi & Hinglish).

Consent enforcement principle:
- Never trust LLM-generated approval booleans or tool/dataset text.
- Never allow preview_order and place_order in the same user turn.
- Normal order (<= INR 2000): Turn N preview -> Turn N+1 explicit confirm -> place_order.
- High-value order (> INR 2000): Turn N preview -> Turn N+1 explicit initial confirm
  -> Turn N+2 separate explicit high-value approval -> approve_high_value_order + place_order.
- Casual Hinglish acknowledgements ('haan', 'theek hai', 'accha', 'chalo') NEVER bypass
  required explicit confirmation.
- Ambiguous, conditional, question, or unrelated messages NEVER count as approval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal

from agent.schemas import PendingConsentSummary

ConsentIntent = Literal["affirmative", "negative", "unrelated_or_ambiguous"]
ConsentTarget = Literal[
    "generic",
    "order_confirm",
    "high_value_approval",
    "cart_replace",
    "order_cancel",
]

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_QUOTED_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)",
    re.I,
)
_BARE_CONFIRM_AMOUNT_RE = re.compile(
    r"\b(?:confirm|approve|कन्फर्म|कनफर्म|अप्रूव)\s+(?:for\s+)?(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)\b",
    re.I,
)


@dataclass(frozen=True)
class ActionConsentDecision:
    """Action-bound consent validation result for a specific server-stored pending action."""

    intent: ConsentIntent
    detected_target: ConsentTarget | None
    quoted_amount_inr: Decimal | None
    matches_action: bool
    error_code: str | None = None
    reason: str | None = None


# Action-specific whole-message affirmative patterns (EN + Hinglish + Devanagari Hindi).
# Each tuple maps strictly to its exact target action so an affirmative reply for one
# action (e.g. "yes, cancel order") can NEVER authorize another (e.g. order placement).
_TARGETED_AFFIRMATIVE_PATTERNS: tuple[tuple[ConsentTarget, re.Pattern[str]], ...] = (
    # --- High-value explicit approval ---
    (
        "high_value_approval",
        re.compile(
            r"^(?:(?:yes|ok|okay|sure)[,!\s]+)?(?:please\s+)?(?:i\s+(?:explicitly\s+)?)?"
            r"(?:confirm|approve)\s+(?:the\s+|my\s+|this\s+)?high[\s-]?value\s+order"
            r"(?:\s+(?:(?:of|for)\s+)?(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?)?[.!।]*$",
            re.I,
        ),
    ),
    # --- Order cancellation confirmation ---
    (
        "order_cancel",
        re.compile(
            r"^(?:yes|ok|okay|sure)[,!\s]+(?:please\s+)?cancel(?:\s+(?:it|the|my|this)?\s*(?:order)?)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_cancel",
        re.compile(
            r"^(?:please\s+)?i\s+(?:explicitly\s+)?(?:confirm|approve)\s+(?:this|the|my)?\s*cancellation[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_cancel",
        re.compile(
            r"^(?:confirm|approve)\s+(?:the\s+|my\s+|this\s+)?(?:order\s+)?cancellation[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_cancel",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+(?:mera\s+|yeh\s+|is\s+)?(?:order\s+)?cancel\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_cancel",
        re.compile(
            r"^(?:हाँ|जी)[,!\s]+(?:मेरा\s+)?ऑर्डर\s+रद्द\s+कर(?:ो|\s*दो|\s*दीजिए)?[।.!]*$"
        ),
    ),
    # --- Cart replacement confirmation ---
    (
        "cart_replace",
        re.compile(
            r"^(?:yes|ok|okay|sure)[,!\s]+(?:please\s+)?replace(?:\s+(?:it|the|my|this)?\s*(?:cart)?)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "cart_replace",
        re.compile(
            r"^(?:please\s+)?i\s+(?:explicitly\s+)?(?:confirm|approve)\s+(?:this|the|my)?\s*(?:cart\s+)?replacement[.!।]*$",
            re.I,
        ),
    ),
    (
        "cart_replace",
        re.compile(
            r"^(?:please\s+)?(?:confirm|approve|replace)\s+(?:the\s+|my\s+|this\s+)?cart(?:\s+replacement)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "cart_replace",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+(?:mera\s+)?cart\s+replace\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "cart_replace",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+replace\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "cart_replace",
        re.compile(
            r"^(?:हाँ|जी)[,!\s]+(?:मेरा\s+)?कार्ट\s+(?:बदल|रिप्लेस)\s+कर(?:ो|\s*दो|\s*दीजिए)?[।.!]*$"
        ),
    ),
    # --- Order placement / confirmation ---
    (
        "order_confirm",
        re.compile(
            r"^(?:(?:yes|ok|okay|sure)[,!\s]+)?(?:please\s+)?(?:i\s+(?:explicitly\s+)?)?"
            r"(?:confirm|approve)\s+(?:the\s+|my\s+|this\s+)?order"
            r"(?:\s+(?:(?:of|for)\s+)?(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^(?:(?:yes|ok|okay|sure)[,!\s]+)?(?:please\s+)?(?:confirm|approve)\s+"
            r"(?:for\s+)?(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^(?:(?:yes|ok|okay|sure)[,!\s]+)?(?:go\s+ahead\s+and\s+|please\s+)?place\s+(?:it|the\s+order|my\s+order|this\s+order)"
            r"(?:\s+(?:of|for)\s+(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+(?:mera\s+)?order\s+(?:confirm|approve|place)\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?\s+(?:confirm|approve)\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^order\s+(?:confirm|approve|place)\s+kar(?:\s*(?:do|dejiye|dijiye)|o)?[.!।]*$",
            re.I,
        ),
    ),
    (
        "order_confirm",
        re.compile(
            r"^(?:हाँ|जी)[,!\s]+(?:मेरा\s+)?ऑर्डर\s+(?:कन्फर्म|कनफर्म|अप्रूव)\s+कर(?:ो|\s*दो|\s*दीजिए)?[।.!]*$"
        ),
    ),
    # --- Generic unambiguous approvals (allowed for the currently displayed pending action) ---
    (
        "generic",
        re.compile(
            r"^(?:yes|yep|yeah|yup|confirmed?|confirm|approved?|approve|proceed|go\s+ahead|do\s+it|ok|okay|sure)[.!।]*$",
            re.I,
        ),
    ),
    (
        "generic",
        re.compile(
            r"^(?:yes|ok|okay|sure)[,!\s]+(?:please\s+)?(?:confirm|approve|proceed|go\s+ahead|do\s+it)[.!।]*$",
            re.I,
        ),
    ),
    (
        "generic",
        re.compile(r"^i\s+(?:explicitly\s+)?(?:confirm|approve)[.!।]*$", re.I),
    ),
    (
        "generic",
        re.compile(
            r"^(?:haan|ha|ji)[,!\s]+(?:confirm|approve)\s+(?:kar\s*(?:do|dijiye|dejiye)|karo|hai)[.!।]*$",
            re.I,
        ),
    ),
)

_AFFIRMATIVE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    rx for _, rx in _TARGETED_AFFIRMATIVE_PATTERNS
)

# Clear rejections (English + Hindi + Hinglish)
_NEGATIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:no|nope|nah|stop|abort|never\s+mind|forget\s+it|don'?t|do\s+not|reject|decline)$", re.I),
    re.compile(r"^(?:no|nope)[,!\s]+(?:don'?t|do\s+not|cancel|stop|keep|skip)\b", re.I),
    re.compile(r"^(?:cancel|don'?t\s+place|do\s+not\s+place)\b", re.I),
    # Hindi / Hinglish rejections
    re.compile(r"^(?:nahi|nahin|naa|mat\s+karo|mat\s+kar|ruko|rehne\s+do|rehnedo|band\s+karo|chhodo|नहीं|मत\s+करो|रुकिए|रुको|रहने\s+दो)(?:\b|$)", re.I),
    re.compile(r"\b(?:mat\s+karo|nahi\s+chahiye|cancel\s+mat|rehne\s+do|नहीं\s+चाहिए)\b", re.I),
)

# Casual / conditional / hedging words disqualify approval (including casual Hinglish!)
_DISQUALIFIERS = re.compile(
    r"(?:\?|\b(?:maybe|perhaps|possibly|probably|might|could|if|unless|but|however|"
    r"wait|later|not\s+sure|hmm|actually|change|modify|instead|except|or\s+|depends|"
    r"shayed|shayad|agar|lekin|par|baad\s+mein|baadme|dekhte\s+hain|pata\s+nahi|"
    r"badal|alag|aur|kuch)\b|शायद|अगर|लेकिन|बाद\s+में|देखते\s+हैं)",
    re.I,
)

# Casual standalone Hinglish acknowledgements MUST be treated as ambiguous, NEVER affirmative
_CASUAL_HINGLISH = re.compile(
    r"^(?:haan|ha|han|hm+|theek\s+hai|thik\s+hai|thk\s+hai|accha|achha|achchha|chalo|sahi\s+hai|"
    r"haan\s+ji|ha\s+ji|ok\s+hai|chalega|chal\s+jayega|हाँ|ठीक\s+है|अच्छा|चलो|सही\s+है|चलेगा)$",
    re.I,
)

_ALLOWED_TARGETS_BY_ACTION: dict[str, frozenset[ConsentTarget]] = {
    "normal_order_confirm": frozenset({"generic", "order_confirm"}),
    "high_value_initial_confirm": frozenset({"generic", "order_confirm"}),
    "high_value_final_approval": frozenset({"generic", "order_confirm", "high_value_approval"}),
    "cart_replace_confirm": frozenset({"generic", "cart_replace"}),
    "cancel_order_confirm": frozenset({"generic", "order_cancel"}),
}


def _to_decimal_inr(raw: str | Decimal | None) -> Decimal | None:
    if raw is None:
        return None
    try:
        cleaned = str(raw).replace(",", "").strip()
        if not cleaned:
            return None
        return Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def _extract_quoted_amounts(normalized_message: str) -> list[Decimal]:
    raw_matches = _QUOTED_AMOUNT_RE.findall(normalized_message)
    if not raw_matches:
        raw_matches = _BARE_CONFIRM_AMOUNT_RE.findall(normalized_message)
    amounts: list[Decimal] = []
    for raw in raw_matches:
        val = _to_decimal_inr(raw)
        if val is not None:
            amounts.append(val)
    return amounts


def _detect_affirmative_target(cleaned: str) -> ConsentTarget | None:
    for target, rx in _TARGETED_AFFIRMATIVE_PATTERNS:
        if rx.match(cleaned):
            return target
    return None


def classify_user_consent(message: str) -> ConsentIntent:
    """Conservatively classify a user reply as affirmative, negative, or ambiguous/unrelated."""
    normalized = (message or "").translate(_DEVANAGARI_DIGITS)
    cleaned = normalized.strip().rstrip(".!।").strip()
    if not cleaned:
        return "unrelated_or_ambiguous"

    if "?" in normalized or _DISQUALIFIERS.search(normalized):
        return "unrelated_or_ambiguous"

    # Match explicit affirmative action phrases BEFORE generic negative words
    # (so e.g. 'yes, cancel order' is recognized as an affirmative cancel target).
    if _CASUAL_HINGLISH.match(cleaned):
        return "unrelated_or_ambiguous"

    if _detect_affirmative_target(cleaned) is not None:
        return "affirmative"

    for rx in _NEGATIVE_PATTERNS:
        if rx.search(cleaned):
            return "negative"

    return "unrelated_or_ambiguous"


def classify_user_consent_for_action(
    message: str,
    *,
    pending_action_type: str,
    quoted_total_inr: str | Decimal | None = None,
) -> ActionConsentDecision:
    """Strictly bind user consent to the exact pending action type and quoted total.

    Prevents cross-action confirmation bypass (e.g., "yes, cancel order" MUST NOT place
    a pending order; "yes, confirm order" MUST NOT cancel an order; wrong quoted totals
    are rejected before opening an MCP session or calling Gemini).
    """
    normalized = (message or "").translate(_DEVANAGARI_DIGITS)
    cleaned = normalized.strip().rstrip(".!।").strip()
    if not cleaned:
        return ActionConsentDecision(
            intent="unrelated_or_ambiguous",
            detected_target=None,
            quoted_amount_inr=None,
            matches_action=False,
            error_code="AMBIGUOUS_CONSENT",
            reason="Empty reply does not confirm any pending action.",
        )

    if "?" in normalized or _DISQUALIFIERS.search(normalized):
        return ActionConsentDecision(
            intent="unrelated_or_ambiguous",
            detected_target=None,
            quoted_amount_inr=None,
            matches_action=False,
            error_code="AMBIGUOUS_CONSENT",
            reason="Conditional, hedged, or question replies never confirm a pending action.",
        )

    if _CASUAL_HINGLISH.match(cleaned):
        return ActionConsentDecision(
            intent="unrelated_or_ambiguous",
            detected_target=None,
            quoted_amount_inr=None,
            matches_action=False,
            error_code="AMBIGUOUS_CONSENT",
            reason="Casual acknowledgement is not explicit confirmation.",
        )

    target = _detect_affirmative_target(cleaned)
    if target is None:
        for rx in _NEGATIVE_PATTERNS:
            if rx.search(cleaned):
                return ActionConsentDecision(
                    intent="negative",
                    detected_target=None,
                    quoted_amount_inr=None,
                    matches_action=False,
                )
        return ActionConsentDecision(
            intent="unrelated_or_ambiguous",
            detected_target=None,
            quoted_amount_inr=None,
            matches_action=False,
        )

    allowed_targets = _ALLOWED_TARGETS_BY_ACTION.get(pending_action_type)
    if not allowed_targets or target not in allowed_targets:
        return ActionConsentDecision(
            intent="affirmative",
            detected_target=target,
            quoted_amount_inr=None,
            matches_action=False,
            error_code="CONSENT_ACTION_MISMATCH",
            reason=(
                f"Your reply refers to '{target}', which does not match the pending action "
                f"'{pending_action_type}'. No order or change was executed."
            ),
        )

    quoted_amounts = _extract_quoted_amounts(cleaned)
    if len(set(quoted_amounts)) > 1:
        return ActionConsentDecision(
            intent="unrelated_or_ambiguous",
            detected_target=target,
            quoted_amount_inr=None,
            matches_action=False,
            error_code="AMBIGUOUS_CONSENT",
            reason="Multiple conflicting amounts were mentioned. No action was executed.",
        )

    user_amount = quoted_amounts[0] if quoted_amounts else None
    if user_amount is not None:
        if pending_action_type not in {
            "normal_order_confirm",
            "high_value_initial_confirm",
            "high_value_final_approval",
        }:
            return ActionConsentDecision(
                intent="affirmative",
                detected_target=target,
                quoted_amount_inr=user_amount,
                matches_action=False,
                error_code="CONSENT_ACTION_MISMATCH",
                reason=(
                    f"An order amount (₹{user_amount}) does not match the pending action "
                    f"'{pending_action_type}'. No change was executed."
                ),
            )
        expected_amount = _to_decimal_inr(quoted_total_inr)
        if expected_amount is None or user_amount != expected_amount:
            exp_label = f"₹{expected_amount}" if expected_amount is not None else "unavailable"
            return ActionConsentDecision(
                intent="affirmative",
                detected_target=target,
                quoted_amount_inr=user_amount,
                matches_action=False,
                error_code="CONSENT_AMOUNT_MISMATCH",
                reason=(
                    f"The quoted amount ₹{user_amount} does not match the pending order total "
                    f"({exp_label}). No order was placed."
                ),
            )

    return ActionConsentDecision(
        intent="affirmative",
        detected_target=target,
        quoted_amount_inr=user_amount,
        matches_action=True,
    )


def is_pending_expired(pending: dict[str, Any] | None, now: datetime | None = None) -> bool:
    if not pending:
        return True
    raw_exp = pending.get("expires_at")
    if not raw_exp:
        return False
    try:
        exp_dt = datetime.fromisoformat(str(raw_exp).replace("Z", "+00:00"))
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    current = now or datetime.now(timezone.utc)
    return exp_dt <= current


def build_pending_from_preview(
    preview_payload: dict[str, Any],
    *,
    user_id: str,
    turn_number: int,
) -> dict[str, Any]:
    requires_hv = bool(preview_payload.get("requires_high_value_reconfirm"))
    pricing = preview_payload.get("pricing") or {}
    items = [
        {
            "dish_id": i.get("dish_id"),
            "name": i.get("name"),
            "quantity": i.get("quantity"),
            "line_total_inr": str(i.get("line_total_inr")),
        }
        for i in (preview_payload.get("items") or [])
    ]
    total_str = str(pricing.get("total_inr", "0.00"))
    return {
        "action_type": "high_value_initial_confirm" if requires_hv else "normal_order_confirm",
        "stage": "AWAITING_INITIAL_CONFIRM",
        "user_id": user_id,
        "turn_number": turn_number,
        "confirmation_id": preview_payload.get("confirmation_id"),
        "requires_high_value_reconfirm": requires_hv,
        "expires_at": str(preview_payload.get("expires_at") or ""),
        "restaurant_id": preview_payload.get("restaurant_id"),
        "restaurant_name": preview_payload.get("restaurant_name"),
        "quoted_total_inr": total_str,
        "delivery_address": preview_payload.get("delivery_address"),
        "eta_minutes": preview_payload.get("eta_minutes"),
        "items_summary": items,
        "prompt_to_user": _format_preview_prompt(
            restaurant_name=str(preview_payload.get("restaurant_name") or ""),
            items=items,
            total_str=total_str,
            address=str(preview_payload.get("delivery_address") or ""),
            eta_minutes=preview_payload.get("eta_minutes"),
            requires_hv=requires_hv,
        ),
    }


def _format_preview_prompt(
    *,
    restaurant_name: str,
    items: list[dict[str, Any]],
    total_str: str,
    address: str,
    eta_minutes: int | None,
    requires_hv: bool,
) -> str:
    item_text = ", ".join(
        f"{i['quantity']}× {i['name']} ({i['dish_id']}, ₹{i['line_total_inr']})"
        for i in items
    )
    hv_note = (
        " Because this order exceeds ₹2,000, a second separate high-value approval will be requested next."
        if requires_hv
        else ""
    )
    return (
        f"Please confirm your order from {restaurant_name}: {item_text}. "
        f"Total: ₹{total_str}. Delivery to: {address}. ETA: {eta_minutes} mins.{hv_note} "
        "Reply 'yes, confirm order' (or 'haan, order confirm karo') to confirm, or 'no' / 'nahi' to cancel."
    )


def promote_to_high_value_final_stage(
    pending: dict[str, Any], *, turn_number: int
) -> dict[str, Any]:
    updated = dict(pending)
    updated["action_type"] = "high_value_final_approval"
    updated["stage"] = "AWAITING_HIGH_VALUE_APPROVAL"
    updated["turn_number"] = turn_number
    updated["prompt_to_user"] = (
        f"HIGH-VALUE ORDER APPROVAL REQUIRED: This order totals ₹{updated['quoted_total_inr']} "
        f"at {updated.get('restaurant_name')}, which exceeds ₹2,000. "
        f"Reply 'approve' or 'yes, confirm ₹{updated['quoted_total_inr']}' to place it, "
        "or 'no' to cancel."
    )
    return updated


def build_pending_cart_replace(
    *,
    user_id: str,
    turn_number: int,
    dish_id: str,
    quantity: int,
    current_restaurant_id: str | None,
    requested_restaurant_id: str | None,
) -> dict[str, Any]:
    return {
        "action_type": "cart_replace_confirm",
        "stage": "AWAITING_CART_REPLACE_CONFIRM",
        "user_id": user_id,
        "turn_number": turn_number,
        "dish_id": dish_id,
        "quantity": quantity,
        "restaurant_id": requested_restaurant_id,
        "current_restaurant_id": current_restaurant_id,
        "items_summary": [{"dish_id": dish_id, "quantity": quantity}],
        "prompt_to_user": (
            f"Your cart currently has items from restaurant {current_restaurant_id}. "
            f"Replace your cart with {quantity}× {dish_id} from {requested_restaurant_id}? "
            "Reply 'yes, replace cart' to replace or 'no' to keep your current cart."
        ),
    }


def build_pending_cancel_order(
    *,
    user_id: str,
    turn_number: int,
    order_id: str,
    reason: str | None,
) -> dict[str, Any]:
    return {
        "action_type": "cancel_order_confirm",
        "stage": "AWAITING_CANCEL_CONFIRM",
        "user_id": user_id,
        "turn_number": turn_number,
        "order_id": order_id,
        "reason": reason or "Cancelled by user.",
        "prompt_to_user": (
            f"Are you sure you want to cancel order {order_id}? "
            "Reply 'yes, cancel' to confirm or 'no' to keep it."
        ),
    }


def to_public_pending_summary(pending: dict[str, Any] | None) -> PendingConsentSummary | None:
    """Strip internal confirmation tokens before returning pending state to API clients."""
    if not pending:
        return None
    raw_exp = pending.get("expires_at")
    exp_dt = None
    if raw_exp:
        try:
            exp_dt = datetime.fromisoformat(str(raw_exp).replace("Z", "+00:00"))
        except ValueError:
            exp_dt = None
    return PendingConsentSummary(
        action_type=str(pending.get("action_type", "")),
        stage=str(pending.get("stage", "")),
        expires_at=exp_dt,
        restaurant_id=pending.get("restaurant_id"),
        restaurant_name=pending.get("restaurant_name"),
        quoted_total_inr=pending.get("quoted_total_inr"),
        delivery_address=pending.get("delivery_address"),
        eta_minutes=pending.get("eta_minutes"),
        order_id=pending.get("order_id"),
        items_summary=list(pending.get("items_summary") or []),
        prompt_to_user=str(pending.get("prompt_to_user") or ""),
    )
