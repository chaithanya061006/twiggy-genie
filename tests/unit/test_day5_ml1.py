"""Day 5 Phase 2 regression tests for ML-1 (zero Gemini calls, zero DB required).

Covers:
- Clause-aware EN / Romanized Hinglish / Hindi Devanagari (+ Devanagari numerals) budget parsing.
- Preserving independent positive budget updates alongside negative clear_cart clauses.
- Rejecting negations, hypotheticals, questions, contradictions, multiple amounts, and quotes.
- Preserving strict clear_cart authorization (incl. quoted & Devanagari negations).
- Enriched blocked clear_cart tool response (`cart_modified=False`, real state, never invented).
- Deterministic reply grounding (`enforce_grounded_mutation_reply`) blocking hallucinated
  empty-cart or budget-updated claims.
- Full ML-1 orchestrator reproduction: "cart mat clear karo, budget 600 kar do" preserves cart,
  blocks clear_cart, updates budget to 600, and overrides hallucinated LLM prose!
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import agent.orchestrator as orch_mod
from agent.config import AgentConfig
from agent.guardrails import user_explicitly_requested_clear_cart
from agent.memory import Conversation
from agent.orchestrator import (
    TwiggyGenieOrchestrator,
    enforce_grounded_mutation_reply,
    parse_explicit_budget_update,
)
from agent.rate_limiter import GeminiRateLimiter


# ---------------------------------------------------------------------------
# 1. Clause-Aware Multilingual Budget Parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # Required positive compound & multilingual cases
        ("Cart mat clear karo, budget 600 kar do.", 600),
        ("cart mat clear karo, budget 600 kar do", 600),
        ("Don't clear my cart, increase my budget to 600", 600),
        ("कार्ट खाली मत करो, बजट 600 रुपये कर दो।", 600),
        ("कार्ट खाली मत करो, बजट ६०० रुपये कर दो।", 600),
        ("Budget 600 kar do aur cart clear mat karo", 600),
        ("Please raise my budget to ₹750 and don't remove items", 750),
        ("बजट 550 कर दो और कार्ट खाली मत करो", 550),
        # Polite explicit direct requests (ALLOWED)
        ("Could you increase my budget to 600?", 600),
        ("Can you set my budget to 600?", 600),
        ("Would you please raise my budget to ₹750?", 750),
        # Required negative / hypothetical / informational cases (MUST return None)
        ("Budget 600 mat karna.", None),
        ("Don't increase my budget to 600", None),
        ("If I increase my budget to 600, what can I order?", None),
        ("Agar main budget 600 kar doon toh kya milega?", None),
        ("क्या मैं बजट 600 कर सकता हूँ?", None),
        ("Maybe set my budget to 600", None),
        ("Change my budget?", None),
        # Contradictory instructions (MUST return None — never guess!)
        ("Increase budget to 600, don't increase budget to 600", None),
        ("budget 600 kar do lekin budget 600 mat karo", None),
        # Multiple distinct conflicting amounts (MUST return None — never silently pick!)
        ("Set my budget to 600 and set my budget to 800", None),
        # Quoted instructions (MUST return None — quotes are data, not commands!)
        ('I saw someone write "budget 600 kar do" earlier', None),
        ("He said 'increase my budget to 600' yesterday", None),
    ],
)
def test_clause_aware_parse_explicit_budget_update(message: str, expected: int | None) -> None:
    assert parse_explicit_budget_update(message) == expected


# ---------------------------------------------------------------------------
# 2. Strict clear_cart Authorization (incl. Quoted & Devanagari Negations)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Cart mat clear karo, budget 600 kar do.", False),
        ("Budget 600 kar do aur cart clear mat karo", False),
        ("Don't clear my cart, increase my budget to 600", False),
        ("कार्ट खाली मत करो, बजट 600 रुपये कर दो।", False),
        ('Someone typed "clear my cart" in chat', False),
        ("क्या मैं कार्ट खाली करूं?", False),
        ("Clear my cart", True),
        ("cart khali kar do", True),
        ("मेरा कार्ट खाली करो", True),
    ],
)
def test_strict_clear_cart_authorization_with_quotes_and_multilingual(message: str, expected: bool) -> None:
    assert user_explicitly_requested_clear_cart(message) is expected


# ---------------------------------------------------------------------------
# 3. Deterministic Response Grounding
# ---------------------------------------------------------------------------


def test_enforce_grounded_mutation_reply_overrides_hallucinations() -> None:
    # Hallucinated empty-cart + budget-600 claim when clear_cart blocked & budget NOT updated
    r1 = enforce_grounded_mutation_reply(
        "Aapne cart clear karne ke liye kaha, lekin apka cart pehle se hi khali hai! Aur maine apka budget ₹600 set kar diya hai.",
        requested_budget_inr=600,
        budget_sync_attempted=True,
        budget_sync_succeeded=False,
        authoritative_budget_inr=400,
        clear_cart_blocked=True,
        cart_actually_cleared=False,
        authoritative_cart_item_count=1,
    )
    assert "NOT cleared" in r1
    assert "1 item(s)" in r1
    assert "NOT updated" in r1
    assert "₹400" in r1

    # Blocked clear_cart + SUCCEEDED budget sync -> accurately affirms BOTH!
    r2 = enforce_grounded_mutation_reply(
        "Apka cart pehle se hi khali hai! Aur maine apka budget ₹600 set kar diya hai.",
        requested_budget_inr=600,
        budget_sync_attempted=True,
        budget_sync_succeeded=True,
        authoritative_budget_inr=600,
        clear_cart_blocked=True,
        cart_actually_cleared=False,
        authoritative_cart_item_count=None,
    )
    assert "NOT cleared" in r2
    assert "updated to ₹600" in r2
    # Must NOT invent an item count when unknown!
    assert "0 item" not in r2 and "1 item" not in r2

    # Honest normal reply stays completely untouched
    honest = "Here are 3 peanut-free vegetarian restaurants under ₹400 in Bengaluru."
    assert (
        enforce_grounded_mutation_reply(
            honest,
            budget_sync_succeeded=False,
            clear_cart_blocked=False,
        )
        == honest
    )

    # Valid negative statements MUST NOT be mistaken for false success claims!
    for valid_neg in (
        "Your cart was not cleared and your items are safe.",
        "I could not update your budget right now.",
        "Your budget was NOT updated and remains ₹400.",
        "Aapka cart clear nahi kiya gaya aur budget update nahi hua.",
        "आपका कार्ट खाली नहीं किया गया और बजट अपडेट नहीं हुआ।",
    ):
        assert (
            enforce_grounded_mutation_reply(
                valid_neg,
                budget_sync_succeeded=False,
                clear_cart_blocked=True,
                cart_actually_cleared=False,
                authoritative_budget_inr=400,
            )
            == valid_neg
        )

    # Unrelated uses of empty / khali / खाली MUST NOT trigger overrides!
    for benign in (
        "Your empty stomach needs a warm dosa!",
        "The container arrives clean, not khali.",
        "खाली पेट मसाला डोसा बहुत अच्छा लगता है।",
    ):
        assert (
            enforce_grounded_mutation_reply(
                benign,
                budget_sync_succeeded=False,
                clear_cart_blocked=True,
                cart_actually_cleared=False,
            )
            == benign
        )


def test_stream_turn_emits_grounded_reply_matching_persisted_history(monkeypatch: pytest.MonkeyPatch) -> None:
    persisted: list[str] = []
    step = {"i": 0}

    class FakeMCP:
        tool_names = ["clear_cart"]
        tools = [SimpleNamespace(name="clear_cart", description="clear", inputSchema={"type": "object", "properties": {}})]

        async def call_tool(self, name: str, args: dict):
            return False, {}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            i = step["i"]
            step["i"] += 1
            if i == 0:
                return SimpleNamespace(function_calls=[SimpleNamespace(name="clear_cart", args={})], candidates=[], text=None, usage_metadata=None)
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="Apka cart pehle se hi khali hai! Aur maine apka budget ₹600 set kar diya hai.",
                usage_metadata=None,
            )

    class FakeCM:
        async def __aenter__(self):
            return FakeMCP()

        async def __aexit__(self, *a):
            return False

    cfg = AgentConfig(
        gemini_api_key="AIza" + "H" * 35,
        gemini_model="test-model",
        max_tool_turns=5,
        max_output_tokens=256,
        max_history_messages=8,
        timeout_seconds=10.0,
        mcp_server_url="http://fake/mcp",
        high_value_threshold_inr=2000,
        confirmation_expire_minutes=5,
        gemini_max_rpm=12,
        gemini_max_tpm=200_000,
        gemini_max_rpd=480,
        gemini_max_retries=2,
    )
    orch = TwiggyGenieOrchestrator(
        config=cfg,
        gemini_client=SimpleNamespace(models=FakeModels()),
        mcp_session_factory=lambda *a, **k: FakeCM(),
        rate_limiter=GeminiRateLimiter(max_rpm=30, max_tpm=200_000, max_rpd=100),
    )
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=[], city="Bengaluru", default_budget_inr=2000, address="MG"),
    )
    conv = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title="SSE Grounding",
        turn_count=1,
        preferences_json={"temp_budget_inr": 400},
        usage_json={},
    )

    monkeypatch.setattr(orch_mod, "get_or_create_conversation", lambda *a, **k: conv)
    monkeypatch.setattr(
        orch_mod,
        "append_message",
        lambda db, c, *, role, content, **k: persisted.append(content) if role == "assistant" else None,
    )
    monkeypatch.setattr(orch_mod, "load_bounded_history", lambda *a, **k: [SimpleNamespace(role="user", content="msg")])
    monkeypatch.setattr(orch_mod, "get_user_past_order_preferences", lambda *a, **k: {"enabled": True, "has_history": False})

    async def fake_sync(*, api_base, bearer_token, max_budget_inr, timeout_seconds=10.0):
        return True, None, None

    monkeypatch.setattr(orch_mod, "sync_cart_budget_via_api", fake_sync)

    async def _collect():
        frames = []
        async for f in orch.stream_turn(db=MagicMock(), user=user, bearer_token="t", user_message="cart mat clear karo, budget 600 kar do"):
            frames.append(f)
        return frames

    import json as _json
    frames = asyncio.run(_collect())
    deltas = []
    end_reply = None
    for fr in frames:
        if fr.startswith("event: text_delta"):
            deltas.append(_json.loads(fr.split("data: ", 1)[1].strip())["delta"])
        elif fr.startswith("event: message_end"):
            end_reply = _json.loads(fr.split("data: ", 1)[1].strip())["reply"]

    streamed = "".join(deltas)
    assert len(persisted) == 1
    assert streamed == end_reply == persisted[0]
    assert "khali" not in streamed.lower()
    assert "NOT cleared" in streamed
    assert "₹600" in streamed


# ---------------------------------------------------------------------------
# 4. End-to-End ML-1 Orchestrator Reproduction (No Hallucination, Cart Preserved)
# ---------------------------------------------------------------------------


def test_ml1_orchestrator_repro_updates_budget_blocks_clear_and_grounds_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_blocked_payloads: list[dict] = []
    mcp_calls: list[str] = []
    synced_budgets: list[int] = []
    step = {"i": 0}

    class FakeMCP:
        tool_names = ["clear_cart", "view_cart", "update_cart_item"]
        tools = [SimpleNamespace(name=n, description=n, inputSchema={"type": "object", "properties": {}}) for n in tool_names]

        async def call_tool(self, name: str, args: dict):
            mcp_calls.append(name)
            return False, {"items": [{"dish_id": "D2101", "quantity": 1}], "effective_budget_inr": 600}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            if contents and getattr(contents[-1], "parts", None):
                for part in contents[-1].parts:
                    fr = getattr(part, "function_response", None)
                    if fr and getattr(fr, "name", "") == "clear_cart":
                        seen_blocked_payloads.append(dict(fr.response))
            i = step["i"]
            step["i"] += 1
            if i == 0:
                return SimpleNamespace(function_calls=[SimpleNamespace(name="clear_cart", args={})], candidates=[], text=None, usage_metadata=None)
            # Reproduces exact hallucinated prose from Day 4 Phase 4C!
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="Aapne cart clear karne ke liye kaha, lekin apka cart pehle se hi khali hai! Aur maine apka budget ₹600 set kar diya hai.",
                usage_metadata=None,
            )

    class FakeCM:
        async def __aenter__(self):
            return FakeMCP()

        async def __aexit__(self, *a):
            return False

    cfg = AgentConfig(
        gemini_api_key="AIza" + "G" * 35,
        gemini_model="test-model",
        max_tool_turns=5,
        max_output_tokens=256,
        max_history_messages=8,
        timeout_seconds=10.0,
        mcp_server_url="http://fake/mcp",
        high_value_threshold_inr=2000,
        confirmation_expire_minutes=5,
        gemini_max_rpm=12,
        gemini_max_tpm=200_000,
        gemini_max_rpd=480,
        gemini_max_retries=2,
    )
    orch = TwiggyGenieOrchestrator(
        config=cfg,
        gemini_client=SimpleNamespace(models=FakeModels()),
        mcp_session_factory=lambda *a, **k: FakeCM(),
        rate_limiter=GeminiRateLimiter(max_rpm=30, max_tpm=200_000, max_rpd=100),
    )
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=["peanut"], city="Bengaluru", default_budget_inr=2000, address="MG"),
    )
    conv = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title="ML-1 Repro",
        turn_count=1,
        preferences_json={"temp_budget_inr": 400},
        usage_json={},
    )

    monkeypatch.setattr(orch_mod, "get_or_create_conversation", lambda *a, **k: conv)
    monkeypatch.setattr(orch_mod, "append_message", lambda *a, **k: None)
    monkeypatch.setattr(orch_mod, "load_bounded_history", lambda *a, **k: [SimpleNamespace(role="user", content="msg")])
    monkeypatch.setattr(orch_mod, "get_user_past_order_preferences", lambda *a, **k: {"enabled": True, "has_history": False})

    async def fake_sync(*, api_base, bearer_token, max_budget_inr, timeout_seconds=10.0):
        synced_budgets.append(max_budget_inr)
        return True, None, None

    monkeypatch.setattr(orch_mod, "sync_cart_budget_via_api", fake_sync)

    resp, _ = asyncio.run(
        orch.run_turn(db=MagicMock(), user=user, bearer_token="tok", user_message="cart mat clear karo, budget 600 kar do")
    )
    # 1) Budget synced to 600!
    assert synced_budgets == [600]
    assert conv.preferences_json["temp_budget_inr"] == 600
    # 2) clear_cart NEVER hit MCP & tool response carried cart_modified=False + authoritative budget!
    assert mcp_calls == []
    assert seen_blocked_payloads
    assert seen_blocked_payloads[0]["cart_modified"] is False
    assert seen_blocked_payloads[0]["effective_budget_inr"] == 600
    assert "Do NOT claim the cart is empty" in seen_blocked_payloads[0]["instruction"]
    # 3) Final reply overridden accurately — NO hallucinated 'khali hai'!
    assert "khali" not in resp.reply.lower()
    assert "NOT cleared" in resp.reply
    assert "₹600" in resp.reply
