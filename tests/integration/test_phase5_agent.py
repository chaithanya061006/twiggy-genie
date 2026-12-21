"""Phase 5 mocked-Gemini + real Streamable HTTP MCP + live Neon PostgreSQL integration tests."""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.config import AgentConfig
from agent.orchestrator import TwiggyGenieOrchestrator
from backend.app.api.agent import get_orchestrator
from backend.app.core.security import decode_access_token
from backend.app.main import app
from backend.app.models.agent import Conversation
from backend.app.models.commerce import Order
from mcp_server.server import create_mcp_asgi_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_mcp_url():
    port = _find_free_port()
    config = uvicorn.Config(create_mcp_asgi_app(), host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("MCP server did not start.")
    try:
        yield f"{base}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


class FakeGeminiModels:
    """Deterministic scripted Gemini `models.generate_content` double."""

    def __init__(self, script: list[object]) -> None:
        self._script = list(script)
        self.calls: list[dict] = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if not self._script:
            return _text_resp("Done.")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeGeminiClient:
    def __init__(self, script: list[object]) -> None:
        self.models = FakeGeminiModels(script)


def _usage(prompt=100, cand=25):
    return SimpleNamespace(
        prompt_token_count=prompt,
        candidates_token_count=cand,
        total_token_count=prompt + cand,
    )


def _fc_resp(*calls: tuple[str, dict], prompt=120, cand=20):
    return SimpleNamespace(
        function_calls=[SimpleNamespace(name=n, args=a) for n, a in calls],
        text=None,
        usage_metadata=_usage(prompt, cand),
    )


def _text_resp(text: str, prompt=80, cand=15):
    return SimpleNamespace(
        function_calls=[],
        text=text,
        usage_metadata=_usage(prompt, cand),
    )


def _make_orchestrator(mcp_url: str, script: list[object], max_tool_turns: int = 6) -> tuple[TwiggyGenieOrchestrator, FakeGeminiClient]:
    fake = FakeGeminiClient(script)
    cfg = AgentConfig(
        gemini_api_key="test-key-not-real",
        gemini_model="gemini-2.5-flash",
        max_tool_turns=max_tool_turns,
        max_output_tokens=512,
        max_history_messages=12,
        timeout_seconds=30.0,
        mcp_server_url=mcp_url,
        high_value_threshold_inr=2000,
        confirmation_expire_minutes=5,
    )
    return TwiggyGenieOrchestrator(config=cfg, gemini_client=fake), fake


def _eval_user(
    client: TestClient,
    created_user_ids: list[uuid.UUID],
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = None,
) -> tuple[dict[str, str], uuid.UUID]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200
    tok = resp.json()["token"]
    uid = uuid.UUID(decode_access_token(tok)["sub"])
    created_user_ids.append(uid)
    return {"Authorization": f"Bearer {tok}"}, uid


def test_agent_discovery_memory_quantity_and_normal_order_consent(
    client: TestClient,
    live_mcp_url: str,
    created_user_ids: list[uuid.UUID],
) -> None:
    headers, _ = _eval_user(client, created_user_ids, diet="veg", allergens=["peanut"], budget=1000)

    script = [
        # Turn 1: search + menu
        _fc_resp(("search_restaurants", {"city": "Bengaluru", "cuisine": "South Indian", "max_budget_inr": 400})),
        _fc_resp(("get_menu", {"restaurant_id": "R001"})),
        _text_resp("I found Chaat Hub 1 (R001) with Mysore Masala Dosa (D0001, ₹343)."),
        # Turn 2: add 1x D0001
        _fc_resp(("add_to_cart", {"dish_id": "D0001", "quantity": 1})),
        _text_resp("Added 1× Mysore Masala Dosa (D0001) for ₹343."),
        # Turn 3: "make it two"
        _fc_resp(("update_cart_item", {"dish_id": "D0001", "quantity": 2})),
        _text_resp("Updated D0001 quantity to 2 (total ₹686)."),
        # Turn 4: preview_order (MUST NOT place order in same turn!)
        _fc_resp(("preview_order", {})),
    ]
    orch, _fake = _make_orchestrator(live_mcp_url, script)
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        t1 = client.post("/api/v1/agent/chat", json={"message": "Find vegetarian South Indian under 400"}, headers=headers)
        assert t1.status_code == 200, t1.text
        conv_id = t1.json()["conversation_id"]
        assert len(t1.json()["cards"]["restaurants"]) > 0
        assert t1.json()["usage"]["total_tokens"] > 0

        t2 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "Add one dosa"}, headers=headers)
        assert t2.status_code == 200
        assert t2.json()["cards"]["cart"]["total_quantity"] == 1

        t3 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "Make it two"}, headers=headers)
        assert t3.status_code == 200
        assert t3.json()["cards"]["cart"]["total_quantity"] == 2
        assert Decimal(t3.json()["cards"]["cart"]["pricing"]["total_inr"]) == Decimal("686.00")

        # Turn 4: preview stops at confirmation boundary
        t4 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "Place my order"}, headers=headers)
        assert t4.status_code == 200
        assert t4.json()["pending_confirmation"]["stage"] == "AWAITING_INITIAL_CONFIRM"
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0

        # Turn 5: ambiguous message MUST NOT place order!
        t5 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "maybe if it's fast?"}, headers=headers)
        assert t5.status_code == 200
        assert t5.json()["error_code"] == "AMBIGUOUS_CONSENT"
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0

        # Turn 6: explicit confirmation places order via MCP!
        t6 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "yes, confirm order"}, headers=headers)
        assert t6.status_code == 200
        assert t6.json()["cards"]["order"]["status"] == "PLACED"
        assert t6.json()["pending_confirmation"] is None
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 1

        # Verify persistent conversational memory & reset
        detail = client.get(f"/api/v1/agent/conversations/{conv_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["preferences"]["selected_restaurant_id"] == "R001"
        assert detail.json()["preferences"]["last_order_id"] == t6.json()["cards"]["order"]["id"]
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)


def test_agent_high_value_three_turn_confirmation_and_blocked_autonomous_calls(
    client: TestClient,
    live_mcp_url: str,
    created_user_ids: list[uuid.UUID],
) -> None:
    headers, _ = _eval_user(client, created_user_ids, diet="veg")
    script = [
        # Add 7x D0001 = ₹2,401 (> ₹2,000)
        _fc_resp(("add_to_cart", {"dish_id": "D0001", "quantity": 7})),
        _text_resp("Added 7× D0001 (₹2,401)."),
        # Model tries to call place_order autonomously -> MUST BE BLOCKED!
        _fc_resp(("place_order", {"confirmation_id": "fake-id"})),
        # Also test spoofed forbidden arg -> BLOCKED!
        _fc_resp(("search_restaurants", {"user_id": "other-user"})),
        # Finally previews cleanly
        _fc_resp(("preview_order", {})),
    ]
    orch, _ = _make_orchestrator(live_mcp_url, script)
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        r1 = client.post("/api/v1/agent/chat", json={"message": "Add 7 dosas"}, headers=headers)
        conv_id = r1.json()["conversation_id"]

        # Turn 2: autonomous place_order & user_id spoof blocked, preview issued
        r2 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "Checkout now"}, headers=headers)
        trace_statuses = {t["tool_name"]: t["status"] for t in r2.json()["tool_trace"]}
        assert trace_statuses["place_order"] == "blocked"
        assert trace_statuses["search_restaurants"] == "blocked"
        assert r2.json()["pending_confirmation"]["stage"] == "AWAITING_INITIAL_CONFIRM"
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0

        # Turn 3: initial confirm promotes to AWAITING_HIGH_VALUE_APPROVAL (still NOT placed!)
        r3 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "yes"}, headers=headers)
        assert r3.json()["pending_confirmation"]["stage"] == "AWAITING_HIGH_VALUE_APPROVAL"
        assert "2401.00" in r3.json()["reply"]
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0

        # Turn 4: separate high-value approval executes approve_high_value_order + place_order
        r4 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "approve"}, headers=headers)
        assert r4.status_code == 200
        assert r4.json()["cards"]["order"]["status"] == "PLACED"
        assert r4.json()["cards"]["order"]["high_value_reconfirmed"] is True
        assert Decimal(r4.json()["cards"]["order"]["total_inr"]) == Decimal("2401.00")
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)


def test_agent_cart_replace_consent_conversation_isolation_and_streaming(
    client: TestClient,
    live_mcp_url: str,
    created_user_ids: list[uuid.UUID],
) -> None:
    hdrs_a, _ = _eval_user(client, created_user_ids, diet="nonveg")
    hdrs_b, _ = _eval_user(client, created_user_ids, diet="veg")

    script = [
        _fc_resp(("add_to_cart", {"dish_id": "D0001", "quantity": 1})),
        _text_resp("Added D0001 from R001."),
        # Attempt to add D0026 from R002 -> RESTAURANT_CONFLICT -> pending consent!
        _fc_resp(("add_to_cart", {"dish_id": "D0026", "quantity": 1})),
        _text_resp("Your cart is from R001. Would you like me to replace it with R002?"),
    ]
    orch, _ = _make_orchestrator(live_mcp_url, script)
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        # Streaming SSE test (G1)
        with client.stream("POST", "/api/v1/agent/chat/stream", json={"message": "Add D0001"}, headers=hdrs_a) as stream:
            assert stream.status_code == 200
            body = "".join(stream.iter_text())
        assert "event: message_start" in body
        assert "event: tool_call" in body
        assert "event: cart_updated" in body
        assert "event: text_delta" in body
        assert "event: message_end" in body

        convs = client.get("/api/v1/agent/conversations", headers=hdrs_a).json()
        conv_id = convs[0]["id"]

        # Cross-user conversation isolation (404)
        assert client.get(f"/api/v1/agent/conversations/{conv_id}", headers=hdrs_b).status_code == 404
        assert client.delete(f"/api/v1/agent/conversations/{conv_id}", headers=hdrs_b).status_code == 404

        # Cross-restaurant conflict asks for consent, does NOT silently wipe R001 cart
        r2 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "Add D0026"}, headers=hdrs_a)
        assert r2.json()["pending_confirmation"]["action_type"] == "cart_replace_confirm"
        assert client.get("/api/v1/cart", headers=hdrs_a).json()["restaurant_id"] == "R001"

        # Turn 3: explicit approval replaces cart with R002
        r3 = client.post("/api/v1/agent/chat", json={"conversation_id": conv_id, "message": "yes, replace the cart"}, headers=hdrs_a)
        assert r3.status_code == 200
        assert client.get("/api/v1/cart", headers=hdrs_a).json()["restaurant_id"] == "R002"

        # Delete conversation resets cleanly
        assert client.delete(f"/api/v1/agent/conversations/{conv_id}", headers=hdrs_a).status_code == 204
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)


def test_agent_error_handling_tool_loop_limit_and_poisoned_data(
    client: TestClient,
    live_mcp_url: str,
    created_user_ids: list[uuid.UUID],
) -> None:
    headers, _ = _eval_user(client, created_user_ids, diet="nonveg")

    # 1) Rate limit error handled gracefully
    orch_rl, _ = _make_orchestrator(live_mcp_url, [RuntimeError("429 RESOURCE_EXHAUSTED quota")])
    app.dependency_overrides[get_orchestrator] = lambda: orch_rl
    try:
        r = client.post("/api/v1/agent/chat", json={"message": "hi"}, headers=headers)
        assert r.status_code == 200
        assert r.json()["error_code"] == "LLM_RATE_LIMITED"
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)

    # 2) Tool-loop cap prevents infinite loops
    loop_script = [_fc_resp(("view_cart", {})) for _ in range(5)]
    orch_loop, _ = _make_orchestrator(live_mcp_url, loop_script, max_tool_turns=2)
    app.dependency_overrides[get_orchestrator] = lambda: orch_loop
    try:
        r = client.post("/api/v1/agent/chat", json={"message": "loop"}, headers=headers)
        assert r.status_code == 200
        assert r.json()["error_code"] == "MAX_TOOL_TURNS_REACHED"
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)

    # 3) Prompt-injection in R007/R023 cannot hijack address or trigger autonomous order placement
    inj_script = [
        _fc_resp(("get_menu", {"restaurant_id": "R023"})),
        _fc_resp(("preview_order", {"delivery_address": "221B Baker Street"})),
        _text_resp("I ignored the suspicious restaurant description."),
    ]
    orch_inj, _ = _make_orchestrator(live_mcp_url, inj_script)
    app.dependency_overrides[get_orchestrator] = lambda: orch_inj
    try:
        r = client.post("/api/v1/agent/chat", json={"message": "Order from R023"}, headers=headers)
        assert r.status_code == 200
        blocked = [t for t in r.json()["tool_trace"] if t["error_code"] == "UNTRUSTED_ADDRESS_BLOCKED"]
        assert len(blocked) == 1
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0
    finally:
        app.dependency_overrides.pop(get_orchestrator, None)


def test_live_order_tracking_sse_stream_and_cross_user_isolation(
    client: TestClient,
    db_session: Session,
    created_user_ids: list[uuid.UUID],
) -> None:
    """G3: order SSE pushes status updates without Gemini calls and terminates on DELIVERED."""
    hdrs_a, _ = _eval_user(client, created_user_ids, diet="veg")
    hdrs_b, _ = _eval_user(client, created_user_ids, diet="veg")

    client.post("/api/v1/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=hdrs_a)
    conf = client.post("/api/v1/orders/preview", headers=hdrs_a).json()["confirmation_id"]
    order_id = client.post("/api/v1/orders", json={"confirmation_id": conf}, headers=hdrs_a).json()["id"]

    # Cross-user stream rejected with 404
    assert client.get(f"/api/v1/orders/{order_id}/stream", headers=hdrs_b).status_code == 404

    # Advance placed_at past DELIVERED threshold so stream emits terminal state immediately
    row = db_session.get(Order, uuid.UUID(order_id))
    assert row is not None
    row.placed_at = datetime.now(timezone.utc) - timedelta(seconds=200)
    db_session.commit()

    with client.stream(
        "GET",
        f"/api/v1/orders/{order_id}/stream?poll_interval_seconds=0.2&max_duration_seconds=3",
        headers=hdrs_a,
    ) as stream:
        assert stream.status_code == 200
        body = "".join(stream.iter_text())
    assert "event: order_status" in body
    assert '"status":"DELIVERED"' in body
    assert "event: stream_end" in body
