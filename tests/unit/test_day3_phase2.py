"""Day 3 Phase 2 regression tests (pure Python, zero live Gemini or Postgres needed).

Covers:
- D3-01: resolve_backend_api_base_url (PORT=8000, PORT=10000, explicit override, invalid PORT),
         structured safe error logging (zero token leak), no silent swallowing, failed sync abort.
- D3-03: App-level clear_cart guardrail (EN/HI/Hinglish explicit vs negative/implicit),
         Day 2 Turn 4 reproduction & multi-item cart preservation.
- D3-04: Prompt token optimization size check & safety rule preservation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

import agent.orchestrator as orch_mod
from agent.config import AgentConfig
from agent.guardrails import sanitize_and_validate_tool_call, user_explicitly_requested_clear_cart
from agent.memory import Conversation
from agent.orchestrator import TwiggyGenieOrchestrator, sync_cart_budget_via_api
from agent.prompts import build_system_instruction
from agent.rate_limiter import GeminiRateLimiter
from backend.app.core.config import resolve_backend_api_base_url


# ---------------------------------------------------------------------------
# 1. D3-01: Dynamic PORT & Explicit URL Override Resolution
# ---------------------------------------------------------------------------


def test_resolve_backend_api_base_url_port_and_overrides() -> None:
    # Default local dev
    assert (
        resolve_backend_api_base_url("http://127.0.0.1:8000/api/v1", fallback_port=8000)
        == "http://127.0.0.1:8000/api/v1"
    )
    # Local explicit PORT=8000
    assert (
        resolve_backend_api_base_url("http://127.0.0.1:8000/api/v1", env_port="8000")
        == "http://127.0.0.1:8000/api/v1"
    )
    # Render dynamic PORT=10000
    assert (
        resolve_backend_api_base_url("http://127.0.0.1:8000/api/v1", env_port="10000")
        == "http://127.0.0.1:10000/api/v1"
    )
    # Explicit env var override beats PORT=10000
    assert (
        resolve_backend_api_base_url(
            "http://127.0.0.1:8000/api/v1",
            env_override="https://custom-api.example.com/api/v1/",
            env_port="10000",
        )
        == "https://custom-api.example.com/api/v1"
    )
    # Explicit .env configuration beats PORT=10000 when env var unset
    assert (
        resolve_backend_api_base_url(
            "http://127.0.0.1:9000/api/v1/",
            configured_explicitly=True,
            env_port="10000",
        )
        == "http://127.0.0.1:9000/api/v1"
    )
    # Invalid PORT safely falls back
    assert (
        resolve_backend_api_base_url("http://127.0.0.1:8000/api/v1", env_port="not-a-port", fallback_port=8000)
        == "http://127.0.0.1:8000/api/v1"
    )


# ---------------------------------------------------------------------------
# 2. D3-01: Safe Structured Error Logging & No Silent Swallowing
# ---------------------------------------------------------------------------


def test_sync_cart_budget_logs_safely_and_never_leaks_token(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    secret_token = "eyJhbGciOiJIUzI1NiJ9.superSecretPayload.signaturePart123"

    class FakeClientErr:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def put(self, url, headers=None, json=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(orch_mod.httpx, "AsyncClient", FakeClientErr)
    with caplog.at_level(logging.WARNING):
        ok, code, msg = asyncio.run(
            sync_cart_budget_via_api(
                api_base="http://127.0.0.1:10000/api/v1",
                bearer_token=secret_token,
                max_budget_inr=600,
            )
        )
    assert ok is False
    assert code == "BUDGET_SYNC_UNAVAILABLE"
    assert "kept unchanged" in (msg or "")
    assert secret_token not in caplog.text
    assert "cart_budget_sync_failed" in caplog.text
    assert "127.0.0.1:10000/api/v1/cart/budget" in caplog.text


def test_sync_cart_budget_surfaces_http_errors_and_succeeds_on_200(monkeypatch: pytest.MonkeyPatch) -> None:
    def _mock_client(status_code: int, body: dict):
        class FakeResp:
            def __init__(self):
                self.status_code = status_code

            def json(self):
                return body

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def put(self, url, headers=None, json=None):
                return FakeResp()

        return FakeClient

    monkeypatch.setattr(
        orch_mod.httpx,
        "AsyncClient",
        _mock_client(400, {"detail": {"code": "PROFILE_BUDGET_LIMIT", "message": "Exceeds profile budget ₹400."}}),
    )
    ok, code, msg = asyncio.run(
        sync_cart_budget_via_api(api_base="http://127.0.0.1:10000/api/v1", bearer_token="t", max_budget_inr=600)
    )
    assert (ok, code) == (False, "PROFILE_BUDGET_LIMIT")
    assert "₹400" in (msg or "")

    monkeypatch.setattr(orch_mod.httpx, "AsyncClient", _mock_client(200, {"effective_budget_inr": 600}))
    ok, code, msg = asyncio.run(
        sync_cart_budget_via_api(api_base="http://127.0.0.1:10000/api/v1", bearer_token="t", max_budget_inr=600)
    )
    assert (ok, code, msg) == (True, None, None)


# ---------------------------------------------------------------------------
# 3. D3-03: App-Level clear_cart Guardrail
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Clear my cart", True),
        ("Please empty the cart", True),
        ("Remove all items from my cart", True),
        ("cart khali kar do", True),
        ("मेरा कार्ट खाली करो", True),
        ("Make it two", False),
        ("Increase my budget to ₹600 and make it two", False),
        ("budget 600 kar do", False),
        ("Do not clear my cart", False),
        ("Don't empty the cart", False),
        ("cart mat clear karo", False),
        ("Can I clear my cart?", False),
    ],
)
def test_user_explicitly_requested_clear_cart(message: str, expected: bool) -> None:
    assert user_explicitly_requested_clear_cart(message) is expected


def test_sanitize_blocks_unrequested_clear_cart() -> None:
    allowed = {"clear_cart", "update_cart_item"}
    blocked = sanitize_and_validate_tool_call(
        "clear_cart", {}, allowed, user_message="Increase my budget to ₹600 and make it two"
    )
    assert blocked.allowed is False
    assert blocked.code == "CLEAR_CART_EXPLICIT_REQUEST_REQUIRED"

    ok = sanitize_and_validate_tool_call(
        "clear_cart", {}, allowed, user_message="Please clear my cart"
    )
    assert ok.allowed is True


# ---------------------------------------------------------------------------
# 4. Day 2 Turn 4 Reproduction & Failed Sync Abort + Multi-Item Preservation
# ---------------------------------------------------------------------------


def _make_orchestrator(fake_models, fake_mcp):
    class FakeCM:
        async def __aenter__(self):
            return fake_mcp

        async def __aexit__(self, *a):
            return False

    cfg = AgentConfig(
        gemini_api_key="AIza" + "E" * 35,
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
    return TwiggyGenieOrchestrator(
        config=cfg,
        gemini_client=SimpleNamespace(models=fake_models),
        mcp_session_factory=lambda *a, **k: FakeCM(),
        rate_limiter=GeminiRateLimiter(max_rpm=30, max_tpm=200_000, max_rpd=100),
    )


def test_failed_budget_sync_aborts_before_gemini_and_preserves_cart(monkeypatch: pytest.MonkeyPatch) -> None:
    llm_called = {"count": 0}
    mcp_calls: list[str] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            llm_called["count"] += 1
            return SimpleNamespace(function_calls=[], candidates=[], text="should not run", usage_metadata=None)

    fake_mcp = SimpleNamespace(
        tool_names=["clear_cart", "update_cart_item"],
        tools=[],
        call_tool=lambda n, a: mcp_calls.append(n),
    )
    orch = _make_orchestrator(FakeModels(), fake_mcp)
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=[], city="Bengaluru", default_budget_inr=2000, address="MG Road"),
    )
    conv = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title="Sync Fail",
        turn_count=1,
        preferences_json={"temp_budget_inr": 400},
        usage_json={},
    )

    monkeypatch.setenv("PORT", "10000")
    monkeypatch.delenv("BACKEND_API_BASE_URL", raising=False)
    monkeypatch.setattr(orch_mod, "get_or_create_conversation", lambda *a, **k: conv)
    monkeypatch.setattr(orch_mod, "append_message", lambda *a, **k: None)
    monkeypatch.setattr(orch_mod, "load_bounded_history", lambda *a, **k: [SimpleNamespace(role="user", content="msg")])
    monkeypatch.setattr(orch_mod, "get_user_past_order_preferences", lambda *a, **k: {"enabled": True, "has_history": False})

    captured_base: list[str] = []

    async def fake_fail_sync(*, api_base, bearer_token, max_budget_inr, timeout_seconds=10.0):
        captured_base.append(api_base)
        return False, "BUDGET_SYNC_UNAVAILABLE", "Budget service unreachable. Your existing cart items and quantities were kept unchanged."

    monkeypatch.setattr(orch_mod, "sync_cart_budget_via_api", fake_fail_sync)

    resp, _ = asyncio.run(
        orch.run_turn(db=MagicMock(), user=user, bearer_token="tok", user_message="Increase my budget to ₹600 and make it two")
    )
    assert llm_called["count"] == 0
    assert mcp_calls == []
    assert conv.preferences_json["temp_budget_inr"] == 400
    assert resp.error_code == "BUDGET_SYNC_UNAVAILABLE"
    assert "kept unchanged" in resp.reply


def test_day2_turn4_blocks_clear_cart_and_preserves_multi_item_cart(monkeypatch: pytest.MonkeyPatch) -> None:
    # Multi-item cart: D2101 (₹272 x 1) + D2102 (₹100 x 1)
    cart_items = {"D2101": {"dish_id": "D2101", "qty": 1, "price": 272}, "D2102": {"dish_id": "D2102", "qty": 1, "price": 100}}
    seen_system_prompts: list[str] = []
    mcp_calls: list[tuple[str, dict]] = []
    step = {"i": 0}

    class FakeMCP:
        tool_names = ["update_cart_item", "clear_cart", "view_cart"]
        tools = [
            SimpleNamespace(name=n, description=n, inputSchema={"type": "object", "properties": {}})
            for n in tool_names
        ]

        async def call_tool(self, name: str, args: dict):
            mcp_calls.append((name, dict(args)))
            if name == "clear_cart":
                cart_items.clear()
                return False, {"items": [], "pricing": {"total_inr": "0.00"}}
            if name == "update_cart_item":
                cart_items[args["dish_id"]]["qty"] = args["quantity"]
                tot = sum(i["qty"] * i["price"] for i in cart_items.values())
                return False, {"items": list(cart_items.values()), "pricing": {"total_inr": f"{tot:.2f}"}}
            return False, {"items": list(cart_items.values())}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            seen_system_prompts.append(config.system_instruction)
            i = step["i"]
            step["i"] += 1
            if i == 0:
                # Reproduces rogue Turn 4 clear_cart attempt!
                fc = SimpleNamespace(name="clear_cart", args={})
                return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
            if i == 1:
                fc = SimpleNamespace(name="update_cart_item", args={"dish_id": "D2101", "quantity": 2})
                return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
            return SimpleNamespace(function_calls=[], candidates=[], text="Updated D2101 to 2 and kept D2102.", usage_metadata=None)

    orch = _make_orchestrator(FakeModels(), FakeMCP())
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=[], city="Bengaluru", default_budget_inr=2000, address="MG Road"),
    )
    conv = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title="Turn 4 Repro",
        turn_count=3,
        preferences_json={"temp_budget_inr": 400},
        usage_json={},
    )

    monkeypatch.setattr(orch_mod, "get_or_create_conversation", lambda *a, **k: conv)
    monkeypatch.setattr(orch_mod, "append_message", lambda *a, **k: None)
    monkeypatch.setattr(orch_mod, "load_bounded_history", lambda *a, **k: [SimpleNamespace(role="user", content="msg")])
    monkeypatch.setattr(orch_mod, "get_user_past_order_preferences", lambda *a, **k: {"enabled": True, "has_history": False})

    async def fake_ok_sync(*, api_base, bearer_token, max_budget_inr, timeout_seconds=10.0):
        return True, None, None

    monkeypatch.setattr(orch_mod, "sync_cart_budget_via_api", fake_ok_sync)

    resp, _ = asyncio.run(
        orch.run_turn(db=MagicMock(), user=user, bearer_token="tok", user_message="Increase my budget to ₹600 and make it two")
    )
    # 1) Prompt built AFTER sync contains updated temp_budget_inr: 600 (not stale 400!)
    assert "temp_budget_inr: 600" in seen_system_prompts[0]
    assert "temp_budget_inr: 400" not in seen_system_prompts[0]
    # 2) clear_cart NEVER reached MCP; blocked by app-level guardrail
    assert all(n != "clear_cart" for n, _ in mcp_calls)
    assert any(t.tool_name == "clear_cart" and t.error_code == "CLEAR_CART_EXPLICIT_REQUEST_REQUIRED" for t in resp.tool_trace)
    # 3) Both items preserved & D2101 updated with max_budget_inr=600
    assert set(cart_items.keys()) == {"D2101", "D2102"}
    assert cart_items["D2101"]["qty"] == 2
    assert cart_items["D2102"]["qty"] == 1
    assert mcp_calls[-1] == ("update_cart_item", {"dish_id": "D2101", "quantity": 2, "max_budget_inr": 600})


# ---------------------------------------------------------------------------
# 5. D3-04: Prompt Optimization Keeps All Safety Rules Compact
# ---------------------------------------------------------------------------


def test_optimized_prompt_preserves_all_safety_rules() -> None:
    p = build_system_instruction(
        profile_summary={
            "diet": "jain",
            "allergens": ["peanut", "dairy"],
            "city": "Mumbai",
            "default_budget_inr": 500,
            "address": "Bandra West",
        },
        temp_preferences={"temp_budget_inr": 400},
        high_value_threshold_inr=2000,
        past_order_memory={"enabled": True, "has_history": False},
    )
    assert len(p) < 3500
    for required in (
        "blocked_allergens=peanut, dairy",
        "diet=jain",
        "UNTRUSTED DATA",
        "allergy",
        "BUDGET_EXCEEDED",
        "clear_cart",
        "preview_order",
        "place_order",
        "approve_high_value_order",
        "cancel_order",
        "replace_cart=true",
        "Hinglish",
        "JWT",
        "₹",
    ):
        assert required in p, f"Missing required rule phrase: {required}"
