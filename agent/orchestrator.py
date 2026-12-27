"""Twiggy Genie orchestrator: Gemini function-calling + deterministic guardrails + MCP client.

Strict execution flow:
    User -> Consent State Machine / Guardrails -> Gemini (bounded loop) -> MCP Client -> /mcp

Security invariants:
- Never calls commerce services or DB writes directly (always routes through /mcp).
- Never allows preview_order + place_order inside the same user turn.
- Normal orders require explicit approval on a subsequent user turn.
- High-value orders (> INR 2,000) require THREE separate user turns:
    Turn N   : preview_order
    Turn N+1 : explicit initial confirmation -> AWAITING_HIGH_VALUE_APPROVAL
    Turn N+2 : separate explicit high-value approval -> approve_high_value_order + place_order
- Never retries place_order automatically after uncertain network/transport failures.
- Never leaks API keys, JWTs, DB URLs, or internal stack traces.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from sqlalchemy.orm import Session

from agent.config import AgentConfig, get_agent_config
from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)

# Adaptive per-turn read-only exploration bounds (prevents #05/#20/#29 MAX_TOOL_TURNS loops
# while still permitting initial query + broadened/allergy-safe fallback + comparison).
# Mutable cart, confirmation, and order operations are NEVER cached or throttled here.
MAX_SEARCH_CALLS_PER_TURN = 3
MAX_ZERO_RESULT_SEARCHES_PER_TURN = 2
MAX_MENU_PROBES_PER_TURN = 3
from agent.rate_limiter import (
    GeminiQuotaError,
    GeminiRateLimiter,
    call_gemini_with_rate_limit_and_retry,
    estimate_prompt_tokens,
    get_gemini_rate_limiter,
)
from agent.consent import (
    build_pending_cancel_order,
    build_pending_cart_replace,
    build_pending_from_preview,
    classify_user_consent_for_action,
    is_pending_expired,
    promote_to_high_value_final_stage,
    to_public_pending_summary,
)
from agent.guardrails import (
    CONSENT_GATED_TOOLS,
    compact_tool_result_for_llm,
    readable_tool_label,
    redact_secrets,
    sanitize_and_validate_tool_call,
)
from agent.mcp_client import mcp_tools_to_gemini_declarations, open_user_mcp_session
from agent.memory import (
    append_message,
    get_or_create_conversation,
    load_bounded_history,
    merge_usage,
    update_temp_preferences_from_tool,
)
from agent.prompts import build_system_instruction
from agent.schemas import (
    ChatCards,
    ChatResponse,
    ToolTraceEntry,
    UsageMetadataResponse,
)
from agent.streaming import format_sse_event
from backend.app.models.agent import Conversation
from backend.app.models.user import User
from backend.app.services.preferences import get_user_past_order_preferences


def _extract_usage_dict(response: Any) -> dict[str, int]:
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return {"prompt_tokens": 0, "candidate_tokens": 0, "total_tokens": 0}
    return {
        "prompt_tokens": int(getattr(meta, "prompt_token_count", 0) or 0),
        "candidate_tokens": int(getattr(meta, "candidates_token_count", 0) or 0),
        "total_tokens": int(getattr(meta, "total_token_count", 0) or 0),
    }


def _unwrap_exception(exc: BaseException) -> BaseException:
    """Recursively unwrap anyio/asyncio ExceptionGroup to inspect the root cause."""
    cur: BaseException = exc
    while isinstance(cur, BaseExceptionGroup) and cur.exceptions:
        cur = cur.exceptions[0]
    return cur


def _classify_gemini_error(exc: Exception) -> tuple[str, str]:
    root = _unwrap_exception(exc)
    if isinstance(root, GeminiQuotaError):
        return root.code, str(root)
    msg = str(root).lower()
    if isinstance(root, asyncio.TimeoutError) or "timeout" in msg:
        return (
            "LLM_TIMEOUT",
            "The AI assistant timed out. You can still browse menus, update your cart, and place orders directly.",
        )
    if "429" in msg or "quota" in msg or "resource_exhausted" in msg or "rate" in msg:
        return (
            "LLM_RATE_LIMITED",
            "The AI service is temporarily rate-limited or out of quota. Please wait and retry, or use the menu & cart directly.",
        )
    if "503" in msg or "unavailable" in msg or "overloaded" in msg:
        return (
            "LLM_MODEL_UNAVAILABLE",
            "The AI assistant is temporarily unavailable. Please try again shortly, or use the menu & cart directly.",
        )
    if "404" in msg or "not found" in msg:
        return (
            "LLM_MODEL_UNAVAILABLE",
            "The configured Gemini model is currently unavailable.",
        )
    if isinstance(root, genai_errors.APIError):
        return (
            "LLM_API_ERROR",
            "The AI service returned an error. Please try again shortly.",
        )
    return "AGENT_ERROR", "I hit an unexpected issue while handling that request. Please try again."


_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_QUOTED_TEXT_RE = re.compile(r'["“][^"”]*["”]|[\'‘][^\'’]*[\'’]')
_CLAUSE_SPLIT_RE = re.compile(
    r"[,;।\.]+|\b(?:aur|and|but|lekin|par|magar|however)\b|और|लेकिन|पर|मगर",
    re.I,
)

# Whole-message hypothetical, conditional, or informational qualifiers that disqualify mutations.
# Note: polite direct commands like "Could you increase my budget to 600?" and
# "Can you set my budget to 600?" are handled explicitly below.
_POLITE_BUDGET_REQUEST_RE = re.compile(
    r"^\s*(?:please\s+)?(?:can|could|would)\s+you\s+(?:please\s+)?"
    r"(?:increase|raise|bump|update|change|set)\s+(?:my\s+|the\s+)?(?:cart\s+)?budget\s+to\s+"
    r"(?:₹|rs\.?|inr)?\s*(\d{2,6})\s*\??\s*$",
    re.I,
)

_BUDGET_GLOBAL_DISQUALIFIERS_RE = re.compile(
    r"(?:\?|\b(?:what\s+if|if\s+i|if\s+we|if\s+my|if\s+the|suppose|assuming|"
    r"can\s+i|may\s+i|should\s+i|could\s+i|would\s+i|could|would|should|"
    r"maybe|perhaps|might|possibly|agar|shayad|shayed|kya)\b"
    r"|अगर|यदि|शायद|क्या)",
    re.I,
)

# Clause-level negation / past-tense qualifiers (evaluated ONLY within a budget clause so
# negation in an unrelated clause like 'cart mat clear karo' never blocks 'budget 600 kar do').
_BUDGET_CLAUSE_NEGATION_RE = re.compile(
    r"(?:\b(?:do\s+not|don'?t|dont|never|no|not|cannot|can'?t|won'?t|wouldn'?t|shouldn'?t|"
    r"was|were|nahi|nahin|mat)\b|मत|नहीं|न(?=\s|$))",
    re.I,
)

_EXPLICIT_BUDGET_INCREASE_RE = re.compile(
    r"(?:\b(?:increase|raise|bump|update|change|set|make|allow|extend)\b.{0,28}?\bbudget\b[^0-9]{0,18}?(?:₹|rs\.?|inr)?\s*(\d{2,6})\b)"
    r"|(?:\bbudget\b[^0-9]{0,18}?(?:to|at|=|:)?\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})\b\s*(?:kar\s*do|karo|karna|rakh\s*do|rupees|rs\.?|inr)?)"
    r"|(?:बजट[^0-9]{0,18}?(?:₹|rs\.?|inr)?\s*(\d{2,6})\b(?:\s*(?:रुपये|रुपए|₹))?\s*(?:कर\s*दो|करो|रख\s*दो|बढ़ा\s*दो|बढ़ाओ)?)",
    re.I,
)

_NEGATED_SENTENCE_RE = re.compile(
    r"(?:\b(?:not|wasn'?t|weren'?t|isn'?t|couldn'?t|could\s+not|cannot|can'?t|didn'?t|did\s+not|"
    r"never|unable|failed|nahi|nahin|mat)\b|नहीं|मत)",
    re.I,
)

_FALSE_CART_CLEARED_RE = re.compile(
    r"(?:\bcart\s+(?:has\s+been|was|is)\s+(?:now\s+)?(?:cleared|emptied|empty)\b"
    r"|\bcleared\s+(?:your|the)\s+cart\b"
    r"|\bcart\s+(?:pehle\s+se\s+(?:hi\s+)?)?khali\s+hai\b"
    r"|\bcart\s+clear\s+kar\s+diya\b"
    r"|कार्ट\s*(?:पहले\s+से\s+(?:ही\s+)?)?खाली\s+है)",
    re.I,
)

_FALSE_BUDGET_UPDATED_RE = re.compile(
    r"(?:\b(?:updated|set|changed|increased|raised|bumped)\s+(?:your|the)\s+(?:cart\s+)?budget\b"
    r"|\bbudget\b[^.\n]{0,36}?(?:set|updated|increased|raised|changed|kar\s+diya|badha\s+diya|ho\s+gaya)\b"
    r"|बजट[^।\n]{0,36}?(?:कर\s+दिया|बढ़ा\s+दिया|सेट\s+कर\s+दिया|अपडेट\s+कर\s+दिया))",
    re.I,
)


def _has_affirmative_match(text: str, pattern: re.Pattern[str]) -> bool:
    """Return True only if pattern matches in a clause/sentence WITHOUT negation."""
    for seg in re.split(r"[.!?\n।;]+", text):
        s = seg.strip()
        if not s or not pattern.search(s):
            continue
        if _NEGATED_SENTENCE_RE.search(s):
            continue
        return True
    return False


def _normalize_unquoted_text(message: str) -> str:
    """Convert Devanagari numerals to ASCII and remove quoted spans safely."""
    normalized = (message or "").strip().translate(_DEVANAGARI_DIGITS)
    return _QUOTED_TEXT_RE.sub(" ", normalized).strip()


def enforce_grounded_mutation_reply(
    reply: str,
    *,
    requested_budget_inr: int | None = None,
    budget_sync_attempted: bool = False,
    budget_sync_succeeded: bool = False,
    authoritative_budget_inr: int | None = None,
    clear_cart_blocked: bool = False,
    cart_actually_cleared: bool = False,
    authoritative_cart_item_count: int | None = None,
) -> str:
    """Deterministically prevent hallucinated cart-clear or budget-update claims.

    Only intervenes when assistant prose contradicts authoritative per-turn backend state.
    Never invents backend numbers when counts/budgets are unavailable.
    """
    text = (reply or "").strip()
    false_cart_claim = (
        clear_cart_blocked
        and not cart_actually_cleared
        and _has_affirmative_match(text, _FALSE_CART_CLEARED_RE)
    )
    false_budget_claim = (
        not budget_sync_succeeded
        and _has_affirmative_match(text, _FALSE_BUDGET_UPDATED_RE)
    )

    if not false_cart_claim and not false_budget_claim:
        return text

    parts: list[str] = []
    if clear_cart_blocked and not cart_actually_cleared:
        if authoritative_cart_item_count is not None:
            parts.append(
                f"Your cart was NOT cleared and still has {authoritative_cart_item_count} item(s)."
            )
        else:
            parts.append(
                "Your cart was NOT cleared — your existing cart items remain intact."
            )
    if budget_sync_succeeded and authoritative_budget_inr is not None:
        parts.append(f"Your active cart budget has been updated to ₹{authoritative_budget_inr}.")
    elif false_budget_claim or (budget_sync_attempted and not budget_sync_succeeded):
        if authoritative_budget_inr is not None:
            parts.append(
                f"Your budget was NOT updated and remains ₹{authoritative_budget_inr}."
            )
        elif requested_budget_inr is not None:
            parts.append(
                f"Your budget was NOT updated to ₹{requested_budget_inr}."
            )
        else:
            parts.append("Your budget was NOT changed.")
    return " ".join(parts)


async def sync_cart_budget_via_api(
    *,
    api_base: str,
    bearer_token: str,
    max_budget_inr: int,
    timeout_seconds: float = 10.0,
) -> tuple[bool, str | None, str | None]:
    """Synchronize an explicit user budget change via FastAPI ``PUT /cart/budget``.

    Never swallows errors silently and never logs bearer tokens or secrets.
    Returns ``(ok, error_code, user_safe_message)``.
    """
    target_url = f"{api_base.rstrip('/')}/cart/budget"
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.put(
                target_url,
                headers={"Authorization": f"Bearer {bearer_token}"},
                json={"max_budget_inr": max_budget_inr},
            )
    except Exception as exc:
        logger.warning(
            "cart_budget_sync_failed %s",
            json.dumps(
                {
                    "event": "cart_budget_sync_failed",
                    "target_url": target_url,
                    "status_code": None,
                    "error_code": "BUDGET_SYNC_UNAVAILABLE",
                    "error_type": type(exc).__name__,
                    "requested_budget_inr": max_budget_inr,
                }
            ),
        )
        return (
            False,
            "BUDGET_SYNC_UNAVAILABLE",
            (
                f"I couldn't update your cart budget to ₹{max_budget_inr} right now because the "
                "budget service could not be reached. Your existing cart items and quantities were "
                "kept unchanged — please try again in a moment."
            ),
        )

    if resp.status_code == 200:
        return True, None, None

    err_code = "BUDGET_SYNC_FAILED"
    err_msg = None
    try:
        body = resp.json()
        if isinstance(body, dict):
            detail = body.get("detail") if isinstance(body.get("detail"), dict) else body.get("error")
            if isinstance(detail, dict):
                err_code = str(detail.get("code") or detail.get("error_code") or err_code)
                err_msg = detail.get("message")
            elif isinstance(body.get("code"), str):
                err_code = body["code"]
                err_msg = body.get("message")
    except Exception:
        pass

    logger.warning(
        "cart_budget_sync_failed %s",
        json.dumps(
            {
                "event": "cart_budget_sync_failed",
                "target_url": target_url,
                "status_code": resp.status_code,
                "error_code": err_code,
                "error_type": "HTTPStatusError",
                "requested_budget_inr": max_budget_inr,
            }
        ),
    )

    if err_code == "PROFILE_BUDGET_LIMIT" and err_msg:
        return False, err_code, f"{err_msg} Your existing cart items and quantities were kept unchanged."

    return (
        False,
        err_code,
        (
            f"I couldn't update your cart budget to ₹{max_budget_inr} (status {resp.status_code}: "
            f"{err_code}). Your existing cart items and quantities were kept unchanged."
        ),
    )


def parse_explicit_budget_update(message: str) -> int | None:
    """Detect an unambiguous, affirmative user request to set/raise their active cart budget.

    Clause-aware across English, Romanized Hinglish, and Hindi (Devanagari + Arabic numerals):
    - Negation in an unrelated clause (e.g., 'cart mat clear karo, budget 600 kar do') does NOT
      disqualify an independent affirmative budget clause.
    - Quoted instructions, questions, hypotheticals, contradictions, and multiple conflicting
      budget amounts always return None.
    """
    unquoted = _normalize_unquoted_text(message)
    if not unquoted:
        return None
    # Allow unambiguous polite direct commands ("Could you increase my budget to 600?")
    polite = _POLITE_BUDGET_REQUEST_RE.match(unquoted)
    if polite:
        val = int(polite.group(1))
        return val if 50 <= val <= 100_000 else None
    if _BUDGET_GLOBAL_DISQUALIFIERS_RE.search(unquoted):
        return None

    positive_amounts: list[int] = []
    has_negated_budget_clause = False

    for clause in _CLAUSE_SPLIT_RE.split(unquoted):
        part = clause.strip()
        if not part:
            continue
        m = _EXPLICIT_BUDGET_INCREASE_RE.search(part)
        if not m:
            continue
        if _BUDGET_CLAUSE_NEGATION_RE.search(part):
            has_negated_budget_clause = True
            continue
        raw = m.group(1) or m.group(2) or m.group(3)
        if not raw:
            continue
        val = int(raw)
        if 50 <= val <= 100_000:
            positive_amounts.append(val)

    # Reject contradictions (positive + negated budget clauses) or ambiguous distinct amounts
    if has_negated_budget_clause or not positive_amounts:
        return None
    unique_amounts = set(positive_amounts)
    if len(unique_amounts) != 1:
        return None
    return next(iter(unique_amounts))


def _default_gemini_client_factory(config: AgentConfig) -> Any:
    return genai.Client(api_key=config.gemini_api_key)


class TwiggyGenieOrchestrator:
    def __init__(
        self,
        *,
        config: AgentConfig | None = None,
        gemini_client: Any | None = None,
        mcp_session_factory: Any | None = None,
        rate_limiter: GeminiRateLimiter | None = None,
    ) -> None:
        self.config = config or get_agent_config()
        self._injected_gemini_client = gemini_client
        self._mcp_session_factory = mcp_session_factory or open_user_mcp_session
        self._rate_limiter = rate_limiter or get_gemini_rate_limiter(
            max_rpm=self.config.gemini_max_rpm,
            max_tpm=self.config.gemini_max_tpm,
            max_rpd=self.config.gemini_max_rpd,
        )

    def _get_gemini_client(self) -> Any:
        if self._injected_gemini_client is not None:
            return self._injected_gemini_client
        if not self.config.is_gemini_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured in .env.")
        return _default_gemini_client_factory(self.config)

    async def _handle_pending_consent_turn(
        self,
        *,
        user: User,
        conversation: Conversation,
        user_message: str,
        current_turn: int,
        bearer_token: str,
        db: Session,
        emit_event: list[tuple[str, dict[str, Any]]],
    ) -> tuple[bool, str, list[ToolTraceEntry], ChatCards, dict[str, Any] | None, str | None]:
        """Deterministically process replies to a server-stored pending confirmation.

        Returns (handled, reply, trace, cards, new_pending, error_code).
        """
        pending = conversation.pending_action_json
        if not pending:
            return False, "", [], ChatCards(), None, None

        # Verify ownership & turn-boundary invariant
        if pending.get("user_id") != str(user.id):
            return False, "", [], ChatCards(), None, None
        if int(pending.get("turn_number", current_turn)) >= current_turn:
            return False, "", [], ChatCards(), pending, None

        trace: list[ToolTraceEntry] = []
        cards = ChatCards()
        action_type = str(pending.get("action_type", ""))

        # Check expiry for confirmation-token actions
        if action_type in {
            "normal_order_confirm",
            "high_value_initial_confirm",
            "high_value_final_approval",
        } and is_pending_expired(pending):
            return (
                True,
                "Your previous order preview expired (5-minute limit). Please ask me to preview your cart again.",
                trace,
                cards,
                None,
                "CONFIRMATION_EXPIRED",
            )

        consent = classify_user_consent_for_action(
            user_message,
            pending_action_type=action_type,
            quoted_total_inr=pending.get("quoted_total_inr"),
        )
        if consent.intent == "negative":
            return (
                True,
                "Understood — I cancelled that pending request. Nothing was placed or modified.",
                trace,
                cards,
                None,
                None,
            )

        if consent.error_code in {"CONSENT_ACTION_MISMATCH", "CONSENT_AMOUNT_MISMATCH"}:
            # Dismiss the conflicting pending confirmation so a later generic "yes"
            # can NEVER accidentally authorize a stale order, replacement, or cancellation.
            reply = (
                f"{consent.reason} "
                "For safety, I have dismissed that pending confirmation — no order or change "
                "was executed. Please request a fresh preview if you would like to continue."
            )
            return True, reply, trace, cards, None, consent.error_code

        if consent.intent != "affirmative" or not consent.matches_action:
            # Keep pending confirmation intact for ambiguous/conditional replies ONLY if they look like hedging,
            # or let non-confirmation messages run normally without executing the pending action.
            if consent.error_code == "AMBIGUOUS_CONSENT" or any(
                w in user_message.lower()
                for w in ("maybe", "if ", "unless", "not sure", "hmm", "wait", "depends", "?")
            ):
                reply = (
                    "I need an unambiguous confirmation before proceeding — no order or change "
                    "was made. " + str(pending.get("prompt_to_user") or "")
                )
                return True, reply, trace, cards, pending, "AMBIGUOUS_CONSENT"
            return False, "", [], ChatCards(), pending, None

        # --- Unambiguous affirmative consent on a subsequent turn ---
        if action_type == "high_value_initial_confirm":
            promoted = promote_to_high_value_final_stage(pending, turn_number=current_turn)
            emit_event.append(
                ("confirmation_required", {"pending": to_public_pending_summary(promoted).model_dump(mode="json")})
            )
            return True, promoted["prompt_to_user"], trace, cards, promoted, None

        try:
            async with self._mcp_session_factory(
                self.config.mcp_server_url,
                bearer_token,
                timeout_seconds=self.config.timeout_seconds,
            ) as mcp:
                if action_type == "normal_order_confirm":
                    conf_id = str(pending.get("confirmation_id") or "")
                    label = readable_tool_label("place_order")
                    emit_event.append(("tool_call", {"tool_name": "place_order", "label": label}))
                    is_err, res = await mcp.call_tool("place_order", {"confirmation_id": conf_id})
                    if is_err:
                        code = str(res.get("code", "ORDER_ERROR"))
                        msg = str(res.get("message", "Could not place order."))
                        trace.append(
                            ToolTraceEntry(
                                tool_name="place_order",
                                label=label,
                                status="error",
                                summary=msg,
                                error_code=code,
                            )
                        )
                        emit_event.append(("tool_result", {"tool_name": "place_order", "status": "error", "error_code": code}))
                        return True, f"Could not place order: {msg}", trace, cards, None, code
                    cards.order = res
                    trace.append(
                        ToolTraceEntry(
                            tool_name="place_order",
                            label=label,
                            status="ok",
                            summary=f"Order {res.get('id')} placed (₹{res.get('total_inr')}).",
                        )
                    )
                    emit_event.append(("order_placed", {"order": res}))
                    emit_event.append(("order_status", {"order_id": res.get("id"), "status": res.get("status")}))
                    conversation.preferences_json = update_temp_preferences_from_tool(
                        conversation.preferences_json, "place_order", {}, res
                    )
                    reply = (
                        f"Your order `{res.get('id')}` is **PLACED**! "
                        f"Total: ₹{res.get('total_inr')}. ETA: {res.get('eta_minutes')} mins."
                    )
                    return True, reply, trace, cards, None, None

                if action_type == "high_value_final_approval":
                    conf_id = str(pending.get("confirmation_id") or "")
                    expected_total = str(pending.get("quoted_total_inr") or "0.00")

                    # Step 1: distinct high-value approval call via MCP
                    lbl_hv = readable_tool_label("approve_high_value_order")
                    emit_event.append(("tool_call", {"tool_name": "approve_high_value_order", "label": lbl_hv}))
                    hv_err, hv_res = await mcp.call_tool(
                        "approve_high_value_order",
                        {"confirmation_id": conf_id, "expected_total_inr": expected_total},
                    )
                    if hv_err:
                        code = str(hv_res.get("code", "APPROVAL_ERROR"))
                        msg = str(hv_res.get("message", "High-value approval failed."))
                        trace.append(
                            ToolTraceEntry(
                                tool_name="approve_high_value_order",
                                label=lbl_hv,
                                status="error",
                                summary=msg,
                                error_code=code,
                            )
                        )
                        return True, f"High-value approval failed: {msg}", trace, cards, None, code
                    trace.append(
                        ToolTraceEntry(
                            tool_name="approve_high_value_order",
                            label=lbl_hv,
                            status="ok",
                            summary=f"Approved ₹{expected_total}.",
                        )
                    )

                    # Step 2: place order using BOTH tokens
                    lbl_po = readable_tool_label("place_order")
                    emit_event.append(("tool_call", {"tool_name": "place_order", "label": lbl_po}))
                    po_err, po_res = await mcp.call_tool(
                        "place_order",
                        {
                            "confirmation_id": conf_id,
                            "high_value_approval_id": hv_res.get("high_value_approval_id"),
                        },
                    )
                    if po_err:
                        code = str(po_res.get("code", "ORDER_ERROR"))
                        msg = str(po_res.get("message", "Order placement failed."))
                        trace.append(
                            ToolTraceEntry(
                                tool_name="place_order",
                                label=lbl_po,
                                status="error",
                                summary=msg,
                                error_code=code,
                            )
                        )
                        return True, f"Could not place high-value order: {msg}", trace, cards, None, code
                    cards.order = po_res
                    trace.append(
                        ToolTraceEntry(
                            tool_name="place_order",
                            label=lbl_po,
                            status="ok",
                            summary=f"High-value order {po_res.get('id')} placed (₹{po_res.get('total_inr')}).",
                        )
                    )
                    emit_event.append(("order_placed", {"order": po_res}))
                    conversation.preferences_json = update_temp_preferences_from_tool(
                        conversation.preferences_json, "place_order", {}, po_res
                    )
                    reply = (
                        f"Your high-value order `{po_res.get('id')}` is **PLACED**! "
                        f"Total: ₹{po_res.get('total_inr')}. ETA: {po_res.get('eta_minutes')} mins."
                    )
                    return True, reply, trace, cards, None, None

                if action_type == "cart_replace_confirm":
                    dish_id = str(pending.get("dish_id") or "")
                    qty = int(pending.get("quantity") or 1)
                    lbl = readable_tool_label("add_to_cart")
                    emit_event.append(("tool_call", {"tool_name": "add_to_cart", "label": lbl}))
                    is_err, res = await mcp.call_tool(
                        "add_to_cart",
                        {"dish_id": dish_id, "quantity": qty, "replace_cart": True},
                    )
                    if is_err:
                        code = str(res.get("code", "CART_ERROR"))
                        msg = str(res.get("message", "Could not replace cart."))
                        trace.append(
                            ToolTraceEntry(
                                tool_name="add_to_cart", label=lbl, status="error", summary=msg, error_code=code
                            )
                        )
                        return True, f"Could not replace cart: {msg}", trace, cards, None, code
                    cards.cart = res
                    emit_event.append(("cart_updated", {"cart": res}))
                    trace.append(
                        ToolTraceEntry(
                            tool_name="add_to_cart",
                            label=lbl,
                            status="ok",
                            summary=f"Replaced cart with {qty}× {dish_id}.",
                        )
                    )
                    total = (res.get("pricing") or {}).get("total_inr", "0.00")
                    return (
                        True,
                        f"Cart replaced! Added {qty}× {dish_id} from {res.get('restaurant_name')}. Cart total: ₹{total}.",
                        trace,
                        cards,
                        None,
                        None,
                    )

                if action_type == "cancel_order_confirm":
                    oid = str(pending.get("order_id") or "")
                    reason = pending.get("reason")
                    lbl = readable_tool_label("cancel_order")
                    emit_event.append(("tool_call", {"tool_name": "cancel_order", "label": lbl}))
                    is_err, res = await mcp.call_tool(
                        "cancel_order", {"order_id": oid, "reason": reason}
                    )
                    if is_err:
                        code = str(res.get("code", "CANCEL_ERROR"))
                        msg = str(res.get("message", "Could not cancel order."))
                        trace.append(
                            ToolTraceEntry(
                                tool_name="cancel_order", label=lbl, status="error", summary=msg, error_code=code
                            )
                        )
                        return True, f"Could not cancel order: {msg}", trace, cards, None, code
                    cards.order = res
                    emit_event.append(("order_status", {"order_id": res.get("id"), "status": res.get("status")}))
                    trace.append(
                        ToolTraceEntry(
                            tool_name="cancel_order",
                            label=lbl,
                            status="ok",
                            summary=f"Order {oid} cancelled.",
                        )
                    )
                    return True, f"Order `{oid}` has been **CANCELLED**.", trace, cards, None, None
        except Exception as exc:
            # NEVER auto-retry place_order after uncertain network/transport failure!
            msg = (
                "A network error occurred while communicating with the order service. "
                "To avoid duplicate orders, I did NOT retry automatically. "
                "Please check your order status before trying again."
            )
            return True, msg, trace, cards, None, "NETWORK_UNCERTAIN"

        return False, "", [], ChatCards(), None, None

    async def run_turn(
        self,
        *,
        db: Session,
        user: User,
        bearer_token: str,
        user_message: str,
        conversation_id: uuid.UUID | None = None,
    ) -> tuple[ChatResponse, list[tuple[str, dict[str, Any]]]]:
        """Execute one complete user turn with deterministic consent & MCP tool guardrails."""
        emitted_events: list[tuple[str, dict[str, Any]]] = []
        clean_msg = user_message.strip()

        conv = get_or_create_conversation(
            db, user.id, conversation_id, initial_title=clean_msg[:60]
        )
        current_turn = conv.turn_count + 1
        conv.turn_count = current_turn
        if current_turn == 1 and conv.title == "New conversation":
            conv.title = clean_msg[:60]

        append_message(db, conv, role="user", content=clean_msg, turn_number=current_turn)
        db.commit()

        # 1) Check server-controlled pending human consent FIRST (zero LLM token cost!)
        handled, reply, trace, cards, new_pending, err_code = (
            await self._handle_pending_consent_turn(
                user=user,
                conversation=conv,
                user_message=clean_msg,
                current_turn=current_turn,
                bearer_token=bearer_token,
                db=db,
                emit_event=emitted_events,
            )
        )
        if handled:
            conv.pending_action_json = new_pending
            safe_reply = redact_secrets(reply)
            pub_pending = to_public_pending_summary(new_pending)
            append_message(
                db,
                conv,
                role="assistant",
                content=safe_reply,
                turn_number=current_turn,
                tool_trace=[t.model_dump() for t in trace],
                cards=cards.model_dump(mode="json"),
            )
            db.commit()
            return (
                ChatResponse(
                    conversation_id=conv.id,
                    turn_number=current_turn,
                    reply=safe_reply,
                    tool_trace=trace,
                    pending_confirmation=pub_pending,
                    cards=cards,
                    usage=None,
                    error_code=err_code,
                ),
                emitted_events,
            )

        # 2) Run Gemini tool-calling loop over isolated Streamable HTTP MCP session
        profile = user.profile
        trace = []
        cards = ChatCards()
        usage_total = {"prompt_tokens": 0, "candidate_tokens": 0, "total_tokens": 0, "llm_calls": 0}
        pending_action = conv.pending_action_json
        final_reply = ""
        error_code: str | None = None
        # Read-only cache & adaptive loop guards (NEVER applied to mutable cart/order/confirmation tools)
        read_result_cache: dict[tuple[str, str], dict[str, Any]] = {}
        search_call_count = 0
        empty_search_count = 0
        menu_probe_count = 0
        # Authoritative per-turn mutation facts for deterministic reply grounding (ML-1)
        budget_sync_attempted = False
        budget_sync_succeeded = False
        clear_cart_blocked = False
        cart_actually_cleared = False
        authoritative_budget: int | None = None
        authoritative_cart_items: int | None = None

        # Handle explicit user request to raise/set their active cart budget (NEVER from LLM/tools)
        # MUST run BEFORE build_system_instruction so the prompt reflects the updated budget.
        explicit_budget = parse_explicit_budget_update(user_message)
        if explicit_budget is not None:
            prof_cap = profile.default_budget_inr
            if prof_cap is not None and explicit_budget > prof_cap:
                safe_reply = redact_secrets(
                    f"Your profile has a stricter default budget of ₹{prof_cap}, so I cannot raise "
                    f"your active cart budget to ₹{explicit_budget}. Your existing cart items and "
                    "quantities were kept unchanged. Update your profile budget directly if you'd like "
                    "to change this limit."
                )
                trace.append(
                    ToolTraceEntry(
                        tool_name="set_cart_budget",
                        label="Updating active cart budget",
                        status="blocked",
                        summary=f"Requested ₹{explicit_budget} exceeds profile limit ₹{prof_cap}.",
                        error_code="PROFILE_BUDGET_LIMIT",
                    )
                )
                append_message(
                    db,
                    conv,
                    role="assistant",
                    content=safe_reply,
                    turn_number=current_turn,
                    tool_trace=[t.model_dump() for t in trace],
                    cards=cards.model_dump(mode="json"),
                )
                db.commit()
                return (
                    ChatResponse(
                        conversation_id=conv.id,
                        turn_number=current_turn,
                        reply=safe_reply,
                        tool_trace=trace,
                        pending_confirmation=to_public_pending_summary(pending_action),
                        cards=cards,
                        usage=None,
                        error_code="PROFILE_BUDGET_LIMIT",
                    ),
                    emitted_events,
                )

            budget_sync_attempted = True
            api_base = get_settings().resolved_backend_api_base_url
            synced, sync_err_code, sync_msg = await sync_cart_budget_via_api(
                api_base=api_base,
                bearer_token=bearer_token,
                max_budget_inr=explicit_budget,
            )
            if not synced:
                # Abort cleanly rather than letting Gemini hit a stale budget cap and try clear_cart!
                safe_reply = redact_secrets(
                    sync_msg
                    or (
                        f"I couldn't update your cart budget to ₹{explicit_budget}. "
                        "Your existing cart items and quantities were kept unchanged."
                    )
                )
                trace.append(
                    ToolTraceEntry(
                        tool_name="set_cart_budget",
                        label="Updating active cart budget",
                        status="error",
                        summary=f"Budget sync failed ({sync_err_code}). Cart preserved unchanged.",
                        error_code=sync_err_code,
                    )
                )
                append_message(
                    db,
                    conv,
                    role="assistant",
                    content=safe_reply,
                    turn_number=current_turn,
                    tool_trace=[t.model_dump() for t in trace],
                    cards=cards.model_dump(mode="json"),
                )
                db.commit()
                return (
                    ChatResponse(
                        conversation_id=conv.id,
                        turn_number=current_turn,
                        reply=safe_reply,
                        tool_trace=trace,
                        pending_confirmation=to_public_pending_summary(pending_action),
                        cards=cards,
                        usage=None,
                        error_code=sync_err_code,
                    ),
                    emitted_events,
                )

            budget_sync_succeeded = True
            authoritative_budget = explicit_budget
            prefs_copy = dict(conv.preferences_json or {})
            prefs_copy["temp_budget_inr"] = explicit_budget
            conv.preferences_json = prefs_copy

        profile_summary = {
            "diet": profile.diet,
            "allergens": list(profile.allergens or []),
            "city": profile.city,
            "default_budget_inr": profile.default_budget_inr,
            "address": profile.address,
        }
        past_order_memory = get_user_past_order_preferences(db, user)
        system_instruction = build_system_instruction(
            profile_summary=profile_summary,
            temp_preferences=dict(conv.preferences_json or {}),
            high_value_threshold_inr=self.config.high_value_threshold_inr,
            past_order_memory=past_order_memory,
        )

        history_rows = load_bounded_history(
            db, conv.id, self.config.max_history_messages
        )
        contents: list[types.Content] = []
        for row in history_rows:
            gemini_role = "user" if row.role == "user" else "model"
            contents.append(
                types.Content(
                    role=gemini_role,
                    parts=[types.Part.from_text(text=row.content)],
                )
            )

        # Persist & enforce effective budget across ALL turns (profile default + conversation hard cap)
        conv_budget = (conv.preferences_json or {}).get("temp_budget_inr")
        budget_floors = [
            int(b) for b in (profile.default_budget_inr, conv_budget) if b is not None
        ]
        turn_budget_cap: int | None = min(budget_floors) if budget_floors else None

        try:
            gemini_client = self._get_gemini_client()
            async with self._mcp_session_factory(
                self.config.mcp_server_url,
                bearer_token,
                timeout_seconds=self.config.timeout_seconds,
            ) as mcp:
                allowed_tools = set(mcp.tool_names)
                declarations = mcp_tools_to_gemini_declarations(
                    mcp.tools, exclude_names=CONSENT_GATED_TOOLS
                )
                gemini_tools = (
                    [types.Tool(function_declarations=declarations)]
                    if declarations
                    else None
                )

                for _step in range(self.config.max_tool_turns):
                    gen_config = types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        tools=gemini_tools,
                        temperature=0.2,
                        max_output_tokens=self.config.max_output_tokens,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(
                            disable=True
                        ),
                    )
                    est_tokens = estimate_prompt_tokens(system_instruction, contents)
                    response = await call_gemini_with_rate_limit_and_retry(
                        lambda cfg=gen_config: gemini_client.models.generate_content(
                            model=self.config.gemini_model,
                            contents=contents,
                            config=cfg,
                        ),
                        limiter=self._rate_limiter,
                        timeout_seconds=self.config.timeout_seconds,
                        max_retries=self.config.gemini_max_retries,
                        estimated_input_tokens=est_tokens,
                    )
                    u_delta = _extract_usage_dict(response)
                    usage_total["prompt_tokens"] += u_delta["prompt_tokens"]
                    usage_total["candidate_tokens"] += u_delta["candidate_tokens"]
                    usage_total["total_tokens"] += u_delta["total_tokens"]
                    usage_total["llm_calls"] += 1

                    function_calls = list(getattr(response, "function_calls", None) or [])
                    if not function_calls:
                        final_reply = (getattr(response, "text", None) or "").strip()
                        break

                    # Preserve original model Content (retains Gemini 3.x thought_signature!)
                    candidates = getattr(response, "candidates", None) or []
                    if candidates and getattr(candidates[0], "content", None) is not None:
                        contents.append(candidates[0].content)
                    else:
                        model_parts = [
                            types.Part.from_function_call(
                                name=fc.name, args=dict(fc.args or {})
                            )
                            for fc in function_calls
                        ]
                        contents.append(types.Content(role="model", parts=model_parts))

                    func_response_parts: list[types.Part] = []
                    for fc in function_calls:
                        t_name = str(fc.name)
                        t_args = dict(fc.args or {})
                        label = readable_tool_label(t_name)

                        decision = sanitize_and_validate_tool_call(
                            t_name,
                            t_args,
                            allowed_tools,
                            profile_diet=profile.diet,
                            profile_allergens=list(profile.allergens or []),
                            user_message=user_message,
                        )

                        if not decision.allowed:
                            # If Gemini tried to cancel_order directly, convert safely into pending confirmation!
                            if t_name == "cancel_order" and t_args.get("order_id"):
                                pending_action = build_pending_cancel_order(
                                    user_id=str(user.id),
                                    turn_number=current_turn,
                                    order_id=str(t_args["order_id"]),
                                    reason=t_args.get("reason"),
                                )
                                emitted_events.append(
                                    (
                                        "confirmation_required",
                                        {"pending": to_public_pending_summary(pending_action).model_dump(mode="json")},
                                    )
                                )
                                final_reply = pending_action["prompt_to_user"]
                                trace.append(
                                    ToolTraceEntry(
                                        tool_name=t_name,
                                        label=label,
                                        status="awaiting_consent",
                                        summary="Waiting for explicit user confirmation before cancelling.",
                                        error_code=decision.code,
                                    )
                                )
                                break

                            trace.append(
                                ToolTraceEntry(
                                    tool_name=t_name,
                                    label=label,
                                    status="blocked",
                                    summary=str(decision.reason),
                                    error_code=decision.code,
                                )
                            )
                            blocked_payload: dict[str, Any] = {
                                "error": decision.code,
                                "message": decision.reason,
                            }
                            if decision.code == "CLEAR_CART_EXPLICIT_REQUEST_REQUIRED":
                                clear_cart_blocked = True
                                blocked_payload["cart_modified"] = False
                                if authoritative_budget is not None or turn_budget_cap is not None:
                                    blocked_payload["effective_budget_inr"] = (
                                        authoritative_budget if authoritative_budget is not None else turn_budget_cap
                                    )
                                if authoritative_cart_items is not None:
                                    blocked_payload["cart_item_count"] = authoritative_cart_items
                                blocked_payload["instruction"] = (
                                    "Cart was NOT cleared and existing items remain intact. "
                                    "Do NOT claim the cart is empty."
                                )
                            func_response_parts.append(
                                types.Part.from_function_response(
                                    name=t_name,
                                    response=blocked_payload,
                                )
                            )
                            continue

                        # Track & enforce effective budget across search, menu, cart mutations & preview
                        call_args = dict(decision.sanitized_args or {})
                        if t_name == "search_restaurants" and call_args.get("max_budget_inr") is not None:
                            req_b = int(call_args["max_budget_inr"])
                            turn_budget_cap = min(turn_budget_cap, req_b) if turn_budget_cap is not None else req_b
                            prefs_copy = dict(conv.preferences_json or {})
                            prefs_copy["temp_budget_inr"] = turn_budget_cap
                            conv.preferences_json = prefs_copy
                        elif t_name == "get_menu":
                            if call_args.get("max_price") is not None:
                                req_p = int(call_args["max_price"])
                                turn_budget_cap = min(turn_budget_cap, req_p) if turn_budget_cap is not None else req_p
                            elif turn_budget_cap is not None:
                                call_args["max_price"] = turn_budget_cap
                        elif t_name in {"add_to_cart", "update_cart_item", "replace_cart_item", "preview_order"}:
                            if call_args.get("max_budget_inr") is not None:
                                req_b = int(call_args["max_budget_inr"])
                                turn_budget_cap = min(turn_budget_cap, req_b) if turn_budget_cap is not None else req_b
                            elif turn_budget_cap is not None:
                                # ALWAYS enforce persisted hard budget BEFORE cart mutation!
                                call_args["max_budget_inr"] = turn_budget_cap

                        # Deduplicate & reuse identical read-only results within the same turn,
                        # and softly cap runaway empty-search / menu-probe loops without blocking
                        # legitimate multi-restaurant or allergy-safe alternative searches.
                        # Mutable cart, confirmation, and order operations are NEVER cached here.
                        read_key = None
                        if t_name in {"search_restaurants", "get_menu", "view_cart"}:
                            read_key = (t_name, json.dumps(call_args, sort_keys=True))
                            if read_key in read_result_cache:
                                func_response_parts.append(
                                    types.Part.from_function_response(
                                        name=t_name,
                                        response={
                                            "cached_in_turn": True,
                                            "result": read_result_cache[read_key],
                                            "note": (
                                                "Identical read-only query already ran in this turn; "
                                                "reusing its result. Do not repeat it — summarize clearly "
                                                "or choose a distinct next action."
                                            ),
                                        },
                                    )
                                )
                                continue
                            if t_name == "search_restaurants" and (
                                search_call_count >= MAX_SEARCH_CALLS_PER_TURN
                                or empty_search_count >= MAX_ZERO_RESULT_SEARCHES_PER_TURN
                            ):
                                func_response_parts.append(
                                    types.Part.from_function_response(
                                        name=t_name,
                                        response={
                                            "search_limit_reached": True,
                                            "note": (
                                                "Search exploration limit reached for this turn. "
                                                "Stop searching and summarize honestly using the verified "
                                                "results already gathered (or ask whether the user wants "
                                                "to adjust a preference or budget)."
                                            ),
                                        },
                                    )
                                )
                                continue
                            if t_name == "get_menu" and menu_probe_count >= MAX_MENU_PROBES_PER_TURN:
                                func_response_parts.append(
                                    types.Part.from_function_response(
                                        name=t_name,
                                        response={
                                            "menu_probe_limit_reached": True,
                                            "note": (
                                                "Menu comparison limit reached for this turn. "
                                                "Stop probing additional menus and respond clearly "
                                                "using the verified menus already checked."
                                            ),
                                        },
                                    )
                                )
                                continue

                        emitted_events.append(("tool_call", {"tool_name": t_name, "label": label}))
                        is_err, res = await mcp.call_tool(t_name, call_args)

                        if not is_err and read_key is not None:
                            if t_name == "search_restaurants":
                                search_call_count += 1
                                if int(res.get("total", len(res.get("restaurants") or []))) == 0:
                                    empty_search_count += 1
                            elif t_name == "get_menu":
                                menu_probe_count += 1
                            read_result_cache[read_key] = compact_tool_result_for_llm(t_name, res)
                        elif not is_err and t_name in {
                            "add_to_cart",
                            "update_cart_item",
                            "remove_cart_item",
                            "replace_cart_item",
                            "clear_cart",
                        }:
                            # Never return stale cached view_cart after any cart mutation in the same turn
                            for k in [k for k in read_result_cache if k[0] == "view_cart"]:
                                read_result_cache.pop(k, None)

                        if is_err:
                            err_c = str(res.get("code", "TOOL_ERROR"))
                            err_m = str(res.get("message", "Request rejected."))
                            # Convert single-restaurant conflict into explicit consent prompt!
                            if t_name == "add_to_cart" and err_c == "RESTAURANT_CONFLICT":
                                details = res.get("details") or {}
                                pending_action = build_pending_cart_replace(
                                    user_id=str(user.id),
                                    turn_number=current_turn,
                                    dish_id=str((decision.sanitized_args or {}).get("dish_id") or ""),
                                    quantity=int((decision.sanitized_args or {}).get("quantity") or 1),
                                    current_restaurant_id=details.get("current_restaurant_id"),
                                    requested_restaurant_id=details.get("requested_restaurant_id"),
                                )
                                emitted_events.append(
                                    (
                                        "confirmation_required",
                                        {"pending": to_public_pending_summary(pending_action).model_dump(mode="json")},
                                    )
                                )
                                trace.append(
                                    ToolTraceEntry(
                                        tool_name=t_name,
                                        label=label,
                                        status="awaiting_consent",
                                        summary="Cart belongs to another restaurant; asking before replacing.",
                                        error_code=err_c,
                                    )
                                )
                                func_response_parts.append(
                                    types.Part.from_function_response(
                                        name=t_name,
                                        response={
                                            "error": err_c,
                                            "message": pending_action["prompt_to_user"],
                                        },
                                    )
                                )
                                continue

                            trace.append(
                                ToolTraceEntry(
                                    tool_name=t_name,
                                    label=label,
                                    status="error",
                                    summary=err_m,
                                    error_code=err_c,
                                )
                            )
                            emitted_events.append(
                                ("tool_result", {"tool_name": t_name, "status": "error", "error_code": err_c})
                            )
                            func_response_parts.append(
                                types.Part.from_function_response(
                                    name=t_name,
                                    response={"error": err_c, "message": err_m},
                                )
                            )
                            continue

                        # Success: update memory, UI cards, and consent state machine
                        conv.preferences_json = update_temp_preferences_from_tool(
                            conv.preferences_json, t_name, call_args, res
                        )
                        if t_name == "search_restaurants":
                            cards.restaurants = list(res.get("restaurants") or [])[:10]
                        elif t_name == "get_menu":
                            raw_dishes = list(res.get("dishes") or [])
                            if turn_budget_cap is not None:
                                raw_dishes = [
                                    d for d in raw_dishes
                                    if d.get("price_inr") is None or float(d.get("price_inr")) <= float(turn_budget_cap)
                                ]
                            cards.dishes = raw_dishes[:15]
                        elif t_name in {
                            "add_to_cart",
                            "view_cart",
                            "update_cart_item",
                            "remove_cart_item",
                            "replace_cart_item",
                            "clear_cart",
                        }:
                            cards.cart = res
                            if isinstance(res.get("effective_budget_inr"), int):
                                authoritative_budget = res["effective_budget_inr"]
                            if isinstance(res.get("items"), list):
                                authoritative_cart_items = len(res["items"])
                            if t_name == "clear_cart":
                                cart_actually_cleared = True
                            emitted_events.append(("cart_updated", {"cart": res}))
                            # Any cart edit invalidates pending confirmation in conversation memory too
                            if t_name != "view_cart":
                                pending_action = None
                        elif t_name == "preview_order":
                            pending_action = build_pending_from_preview(
                                res, user_id=str(user.id), turn_number=current_turn
                            )
                            pub = to_public_pending_summary(pending_action)
                            cards.preview = pub.model_dump(mode="json") if pub else None
                            emitted_events.append(
                                ("confirmation_required", {"pending": cards.preview})
                            )
                            trace.append(
                                ToolTraceEntry(
                                    tool_name=t_name,
                                    label=label,
                                    status="awaiting_consent",
                                    summary="Order preview ready; waiting for explicit user confirmation.",
                                )
                            )
                            final_reply = pending_action["prompt_to_user"]
                            # Hard turn boundary: NEVER let Gemini continue after preview_order!
                            break
                        elif t_name == "track_order":
                            cards.order = res
                            emitted_events.append(
                                ("order_status", {"order_id": res.get("id"), "status": res.get("status")})
                            )

                        trace.append(
                            ToolTraceEntry(
                                tool_name=t_name,
                                label=label,
                                status="ok",
                                summary=f"Completed {t_name}.",
                            )
                        )
                        emitted_events.append(
                            ("tool_result", {"tool_name": t_name, "status": "ok"})
                        )
                        compact = compact_tool_result_for_llm(t_name, res)
                        func_response_parts.append(
                            types.Part.from_function_response(
                                name=t_name, response=compact
                            )
                        )

                    # Exit immediately after setting a hard consent boundary (preview/cancel)
                    if final_reply:
                        break
                    contents.append(types.Content(role="user", parts=func_response_parts))
                else:
                    # Graceful final tool-less synthesis turn so users get an honest, policy-aware answer
                    # instead of discarding gathered facts (preserves MAX_TOOL_TURNS_REACHED error code).
                    error_code = "MAX_TOOL_TURNS_REACHED"
                    try:
                        synth_contents = list(contents) + [
                            types.Content(
                                role="user",
                                parts=[
                                    types.Part.from_text(
                                        text=(
                                            "You reached the tool-step limit. Without calling any more tools, "
                                            "give a concise, honest answer using only the verified results above. "
                                            "If nothing matched, say so clearly and explicitly state any relevant "
                                            f"budget (default: {profile.default_budget_inr or 'none'}), diet ({profile.diet}), "
                                            f"allergen ({', '.join(profile.allergens or []) or 'none'}), or high-value "
                                            f"(orders above INR {self.config.high_value_threshold_inr} require two separate explicit approvals) policy."
                                        )
                                    )
                                ],
                            )
                        ]
                        synth_cfg = types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=0.2,
                            max_output_tokens=min(self.config.max_output_tokens, 512),
                        )
                        synth_est = estimate_prompt_tokens(system_instruction, synth_contents)
                        synth_resp = await call_gemini_with_rate_limit_and_retry(
                            lambda cfg=synth_cfg: gemini_client.models.generate_content(
                                model=self.config.gemini_model,
                                contents=synth_contents,
                                config=cfg,
                            ),
                            limiter=self._rate_limiter,
                            timeout_seconds=self.config.timeout_seconds,
                            max_retries=self.config.gemini_max_retries,
                            estimated_input_tokens=synth_est,
                        )
                        u_delta = _extract_usage_dict(synth_resp)
                        usage_total["prompt_tokens"] += u_delta["prompt_tokens"]
                        usage_total["candidate_tokens"] += u_delta["candidate_tokens"]
                        usage_total["total_tokens"] += u_delta["total_tokens"]
                        usage_total["llm_calls"] += 1
                        final_reply = (getattr(synth_resp, "text", None) or "").strip()
                    except Exception:
                        final_reply = ""
                    if not final_reply:
                        final_reply = (
                            "I could not find an exact match within the search limit. "
                            "Please check your budget, dietary/allergen filters, or narrow down the dish — "
                            f"note that orders above INR {self.config.high_value_threshold_inr} require two separate explicit approvals."
                        )
        except Exception as exc:
            error_code, final_reply = _classify_gemini_error(exc)

        if not final_reply:
            final_reply = (
                "Could you share a bit more detail — such as cuisine, dish, spice level, or budget?"
            )

        final_reply = enforce_grounded_mutation_reply(
            final_reply,
            requested_budget_inr=explicit_budget,
            budget_sync_attempted=budget_sync_attempted,
            budget_sync_succeeded=budget_sync_succeeded,
            authoritative_budget_inr=(
                authoritative_budget if authoritative_budget is not None else turn_budget_cap
            ),
            clear_cart_blocked=clear_cart_blocked,
            cart_actually_cleared=cart_actually_cleared,
            authoritative_cart_item_count=authoritative_cart_items,
        )
        safe_reply = redact_secrets(final_reply)
        conv.pending_action_json = pending_action
        conv.usage_json = merge_usage(conv.usage_json or {}, usage_total)
        pub_pending = to_public_pending_summary(pending_action)
        usage_resp = UsageMetadataResponse(model=self.config.gemini_model, **usage_total)

        append_message(
            db,
            conv,
            role="assistant",
            content=safe_reply,
            turn_number=current_turn,
            tool_trace=[t.model_dump() for t in trace],
            cards=cards.model_dump(mode="json"),
            usage=usage_resp.model_dump(),
        )
        db.commit()

        return (
            ChatResponse(
                conversation_id=conv.id,
                turn_number=current_turn,
                reply=safe_reply,
                tool_trace=trace,
                pending_confirmation=pub_pending,
                cards=cards,
                usage=usage_resp,
                error_code=error_code,
            ),
            emitted_events,
        )

    async def stream_turn(
        self,
        *,
        db: Session,
        user: User,
        bearer_token: str,
        user_message: str,
        conversation_id: uuid.UUID | None = None,
    ) -> AsyncIterator[str]:
        """Yield structured SSE frames (`message_start` ... `text_delta` ... `message_end`)."""
        yield format_sse_event("message_start", {"status": "started"})
        try:
            chat_resp, events = await self.run_turn(
                db=db,
                user=user,
                bearer_token=bearer_token,
                user_message=user_message,
                conversation_id=conversation_id,
            )
            for ev_name, ev_data in events:
                yield format_sse_event(ev_name, ev_data)

            # Stream text in clean chunks without blocking the event loop
            text = chat_resp.reply
            chunk_size = 48
            for i in range(0, max(1, len(text)), chunk_size):
                yield format_sse_event("text_delta", {"delta": text[i : i + chunk_size]})
                await asyncio.sleep(0)

            if chat_resp.error_code:
                yield format_sse_event(
                    "error",
                    {"code": chat_resp.error_code, "message": chat_resp.reply},
                )

            yield format_sse_event(
                "message_end", chat_resp.model_dump(mode="json")
            )
        except Exception:
            yield format_sse_event(
                "error",
                {"code": "STREAM_ERROR", "message": "Streaming response interrupted."},
            )
            yield format_sse_event("message_end", {"status": "error"})
