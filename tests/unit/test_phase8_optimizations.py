"""Phase 8 regression tests: read-only retries, schema cache, dedup, synthesis, and catalog search."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from agent.guardrails import compact_tool_result_for_llm
from agent.mcp_client import (
    MCPClientSessionWrapper,
    READ_ONLY_MCP_TOOLS,
    clear_tool_schema_cache,
    _get_cached_tools,
    _set_cached_tools,
)


def test_read_only_mcp_retry_retries_transient_error_but_never_mutations() -> None:
    assert "search_restaurants" in READ_ONLY_MCP_TOOLS
    assert "get_menu" in READ_ONLY_MCP_TOOLS
    assert "view_cart" in READ_ONLY_MCP_TOOLS
    assert "track_order" in READ_ONLY_MCP_TOOLS
    assert "place_order" not in READ_ONLY_MCP_TOOLS
    assert "cancel_order" not in READ_ONLY_MCP_TOOLS
    assert "approve_high_value_order" not in READ_ONLY_MCP_TOOLS
    assert "add_to_cart" not in READ_ONLY_MCP_TOOLS

    async def _run() -> None:
        # 1. Read-only tool retries once after transient ConnectError and succeeds
        fake_session = AsyncMock()
        ok_res = SimpleNamespace(isError=False, structuredContent={"total": 2}, content=[])
        fake_session.call_tool.side_effect = [httpx.ConnectError("transient TLS"), ok_res]
        wrap = MCPClientSessionWrapper(fake_session)
        is_err, payload = await wrap.call_tool("search_restaurants", {"city": "Bengaluru"})
        assert is_err is False
        assert payload == {"total": 2}
        assert fake_session.call_tool.call_count == 2

        # 2. Mutating tool (place_order) NEVER auto-retries on transient network error
        fake_mut = AsyncMock()
        fake_mut.call_tool.side_effect = httpx.ReadTimeout("uncertain network")
        wrap_mut = MCPClientSessionWrapper(fake_mut)
        with pytest.raises(httpx.ReadTimeout):
            await wrap_mut.call_tool("place_order", {"confirmation_id": "abc"})
        assert fake_mut.call_tool.call_count == 1

    asyncio.run(_run())


def test_mcp_tool_schema_cache_stores_only_public_metadata() -> None:
    clear_tool_schema_cache()
    url = "https://example.test/mcp"
    assert _get_cached_tools(url) is None
    dummy_tools = [SimpleNamespace(name="search_restaurants")]
    _set_cached_tools(url, dummy_tools)
    cached = _get_cached_tools(url)
    assert cached is not None and len(cached) == 1
    assert cached[0].name == "search_restaurants"
    clear_tool_schema_cache()
    assert _get_cached_tools(url) is None


def test_compact_search_zero_results_adds_non_looping_guidance() -> None:
    res = compact_tool_result_for_llm(
        "search_restaurants",
        {"total": 0, "applied_diet": "veg", "applied_allergens": ["tree_nut"], "restaurants": []},
    )
    assert res["total"] == 0
    assert "Do NOT repeat the same search" in res["guidance"]


def test_orchestrator_deduplicates_read_calls_and_synthesizes_at_step_limit() -> None:
    """Verify duplicate read-only tool calls are skipped and step-limit emits a policy-aware synthesis."""
    import uuid
    from contextlib import asynccontextmanager
    from unittest.mock import MagicMock

    from agent.config import AgentConfig
    from agent.orchestrator import TwiggyGenieOrchestrator
    from backend.app.models.agent import Conversation

    # Fake MCP that counts how many times search_restaurants actually executes
    mcp_call_counts: dict[str, int] = {}

    class FakeMCP:
        tools = [
            SimpleNamespace(
                name="search_restaurants",
                description="Search open restaurants",
                inputSchema={"type": "object", "properties": {"city": {"type": "string"}, "query": {"type": "string"}}},
            )
        ]
        tool_names = {"search_restaurants"}

        async def call_tool(self, name: str, args: dict):
            mcp_call_counts[name] = mcp_call_counts.get(name, 0) + 1
            return False, {"total": 0, "applied_diet": "veg", "applied_allergens": [], "restaurants": []}

    @asynccontextmanager
    async def fake_mcp_factory(*args, **kwargs):
        yield FakeMCP()

    # Fake Gemini always tries the SAME search_restaurants call, then answers on the tool-less synthesis turn
    gemini_calls = 0

    class FakeModels:
        def generate_content(self, model, contents, config):
            nonlocal gemini_calls
            gemini_calls += 1
            if getattr(config, "tools", None):
                fc = SimpleNamespace(name="search_restaurants", args={"city": "Pune", "query": "missing dish"})
                return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="No matching veg dish found within budget ₹400. Note orders above INR 2,000 require two separate explicit approvals.",
                usage_metadata=None,
            )

    fake_gemini = SimpleNamespace(models=FakeModels())
    cfg = AgentConfig(
        gemini_api_key="AIza" + "T" * 35,
        gemini_model="test-model",
        max_tool_turns=3,
        max_output_tokens=256,
        max_history_messages=6,
        timeout_seconds=10.0,
        mcp_server_url="http://fake/mcp",
        high_value_threshold_inr=2000,
        confirmation_expire_minutes=5,
    )
    orch = TwiggyGenieOrchestrator(config=cfg, gemini_client=fake_gemini, mcp_session_factory=fake_mcp_factory)

    # Minimal stub DB + user
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=[], city="Pune", default_budget_inr=400, address="1 Main St"),
    )
    conv = Conversation(id=uuid.uuid4(), user_id=user.id, title="New conversation", turn_count=0, preferences_json={}, usage_json={})
    db = MagicMock()

    import agent.orchestrator as orch_mod
    orig_get = orch_mod.get_or_create_conversation
    orig_app = orch_mod.append_message
    orig_hist = orch_mod.load_bounded_history
    try:
        orch_mod.get_or_create_conversation = lambda *a, **k: conv
        orch_mod.append_message = lambda *a, **k: None
        orch_mod.load_bounded_history = lambda *a, **k: [SimpleNamespace(role="user", content="10 special items")]

        resp, _events = asyncio.run(
            orch.run_turn(db=db, user=user, bearer_token="tok", user_message="10 special items")
        )
    finally:
        orch_mod.get_or_create_conversation = orig_get
        orch_mod.append_message = orig_app
        orch_mod.load_bounded_history = orig_hist

    # MCP executed search_restaurants ONLY ONCE despite 3 Gemini loop iterations!
    assert mcp_call_counts.get("search_restaurants") == 1
    assert gemini_calls == 4  # 3 tool steps + 1 graceful tool-less synthesis
    assert resp.error_code == "MAX_TOOL_TURNS_REACHED"
    assert "400" in resp.reply
    assert "2,000" in resp.reply
