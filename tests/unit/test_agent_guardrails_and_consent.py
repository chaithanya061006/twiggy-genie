"""Fast unit tests for Phase 5 agent guardrails, consent classifier, schemas, and redaction."""

from __future__ import annotations

import asyncio
import json

from agent.consent import (
    build_pending_from_preview,
    classify_user_consent,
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
from agent.mcp_client import mcp_tools_to_gemini_declarations
from agent.streaming import format_sse_event
from mcp_server.server import create_mcp_server


def test_consent_classifier_rejects_ambiguous_and_conditional_messages() -> None:
    # Unambiguous affirmative
    for msg in (
        "yes",
        "Yes!",
        "confirm",
        "approve",
        "yes, confirm order",
        "go ahead and place my order",
        "yes, cancel my order",
        "yes, replace the cart",
    ):
        assert classify_user_consent(msg) == "affirmative", f"Should approve: {msg}"

    # Unambiguous negative
    for msg in ("no", "nope", "stop", "don't place it", "cancel", "never mind"):
        assert classify_user_consent(msg) == "negative", f"Should reject: {msg}"

    # Ambiguous / conditional / questions MUST NOT count as approval
    for msg in (
        "maybe",
        "yes?",
        "ok if it arrives in 20 minutes",
        "sure but make it less spicy",
        "probably",
        "wait, actually change it",
        "order biryani instead",
        "hmm not sure",
        "",
    ):
        assert classify_user_consent(msg) == "unrelated_or_ambiguous", f"Must be ambiguous: {msg}"


def test_guardrails_block_consent_tools_forbidden_args_and_invalid_ids() -> None:
    allowed = {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "approve_high_value_order",
        "cancel_order",
        "update_cart_item",
        "remove_cart_item",
        "replace_cart_item",
    }

    # Autonomous execution of consent-gated tools blocked
    for tool_name in CONSENT_GATED_TOOLS:
        res = sanitize_and_validate_tool_call(tool_name, {"confirmation_id": "x"}, allowed)
        assert res.allowed is False
        assert res.code == "EXPLICIT_USER_CONSENT_REQUIRED"

    # LLM cannot silently set replace_cart=True
    rep = sanitize_and_validate_tool_call(
        "add_to_cart", {"dish_id": "D0001", "quantity": 1, "replace_cart": True}, allowed
    )
    assert rep.allowed is False
    assert rep.code == "CART_REPLACE_CONSENT_REQUIRED"

    # Forbidden identity / bypass arguments blocked
    for bad_key in ("user_id", "high_value_confirmed", "override_allergens", "override_diet"):
        r = sanitize_and_validate_tool_call(
            "search_restaurants", {bad_key: "spoof"}, allowed
        )
        assert r.allowed is False
        assert r.code == "FORBIDDEN_ARGUMENT"

    # Invalid dish & restaurant IDs and quantities rejected
    assert sanitize_and_validate_tool_call("add_to_cart", {"dish_id": "DOSA", "quantity": 1}, allowed).code == "INVALID_DISH_ID"
    assert sanitize_and_validate_tool_call("get_menu", {"restaurant_id": "SpiceHouse7"}, allowed).code == "INVALID_RESTAURANT_ID"
    assert sanitize_and_validate_tool_call("add_to_cart", {"dish_id": "D0001", "quantity": 0}, allowed).code == "INVALID_QUANTITY"
    assert sanitize_and_validate_tool_call("add_to_cart", {"dish_id": "D0001", "quantity": True}, allowed).code == "INVALID_QUANTITY"

    # Address hijack injection blocked
    hijack = sanitize_and_validate_tool_call(
        "preview_order", {"delivery_address": "221B Baker Street"}, allowed
    )
    assert hijack.allowed is False
    assert hijack.code == "UNTRUSTED_ADDRESS_BLOCKED"

    # Valid normalized call allowed
    ok = sanitize_and_validate_tool_call(
        "add_to_cart", {"dish_id": "d0001", "quantity": 2, "extra_allergens": ["peanuts"]}, allowed
    )
    assert ok.allowed is True
    assert ok.sanitized_args == {"dish_id": "D0001", "quantity": 2, "extra_allergens": ["peanut"]}


def test_secret_redaction_and_compaction_hide_raw_confirmation_id() -> None:
    sample = "key=AIza" + "A" * 35 + " uri=postgresql://user:pass@host/db tok=npg_1234567890"
    redacted = redact_secrets(sample)
    assert "AIza" not in redacted
    assert "postgresql://" not in redacted
    assert "npg_" not in redacted

    preview = {
        "confirmation_id": "SECRET_CONF_TOKEN_SHOULD_NOT_GO_TO_LLM",
        "confirmation_state": "AWAITING_HIGH_VALUE_APPROVAL",
        "expires_at": "2099-01-01T00:00:00+00:00",
        "restaurant_id": "R001",
        "restaurant_name": "Chaat Hub 1",
        "items": [{"dish_id": "D0001", "name": "Dosa", "quantity": 7, "line_total_inr": "2401.00"}],
        "pricing": {"total_inr": "2401.00"},
        "eta_minutes": 25,
        "delivery_address": "MG Road",
        "requires_high_value_reconfirm": True,
    }
    compact = compact_tool_result_for_llm("preview_order", preview)
    assert "SECRET_CONF_TOKEN_SHOULD_NOT_GO_TO_LLM" not in json.dumps(compact)

    pending = build_pending_from_preview(preview, user_id="u1", turn_number=1)
    assert pending["action_type"] == "high_value_initial_confirm"
    public = to_public_pending_summary(pending)
    assert public is not None
    assert "SECRET_CONF_TOKEN_SHOULD_NOT_GO_TO_LLM" not in public.model_dump_json()

    promoted = promote_to_high_value_final_stage(pending, turn_number=2)
    assert promoted["action_type"] == "high_value_final_approval"
    assert promoted["turn_number"] == 2
    assert is_pending_expired({"expires_at": "2000-01-01T00:00:00+00:00"}) is True


def test_mcp_schemas_convert_cleanly_to_gemini_declarations() -> None:
    mcp = create_mcp_server()
    tools = asyncio.run(mcp.list_tools())
    decls = mcp_tools_to_gemini_declarations(tools, exclude_names=CONSENT_GATED_TOOLS)
    names = {d.name for d in decls}
    assert "search_restaurants" in names
    assert "get_menu" in names
    assert "add_to_cart" in names
    assert "preview_order" in names
    # Consent-gated tools must NOT be exposed to autonomous LLM tool calling
    assert names.isdisjoint(CONSENT_GATED_TOOLS)
    assert readable_tool_label("search_restaurants") == "Searching open restaurants"


def test_sse_event_formatting() -> None:
    frame = format_sse_event("tool_call", {"tool_name": "get_menu", "label": "Checking menu"})
    assert frame.startswith("event: tool_call\ndata: ")
    assert frame.endswith("\n\n")
    payload = json.loads(frame.split("data: ", 1)[1].strip())
    assert payload["tool_name"] == "get_menu"
