"""Real Streamable HTTP MCP integration tests using the official Python MCP client."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import jwt
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.security import create_access_token, decode_access_token, hash_token
from backend.app.models.catalog import Dish
from backend.app.models.commerce import OrderConfirmation
from mcp_server.server import create_mcp_asgi_app

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}

OPTIONAL_HELPER_TOOLS = {
    "update_cart_item",
    "remove_cart_item",
    "replace_cart_item",
    "clear_cart",
    "approve_high_value_order",
}

INJECTED_RESTAURANT_IDS = (
    "R007",
    "R023",
    "R041",
    "R058",
    "R077",
    "R096",
    "R111",
    "R118",
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def mcp_base_url():
    """Start the real Streamable HTTP MCP ASGI app on an ephemeral localhost port."""
    port = _find_free_port()
    asgi_app = create_mcp_asgi_app()
    config = uvicorn.Config(
        asgi_app,
        host="127.0.0.1",
        port=port,
        log_level="error",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("MCP test server failed to start in time.")

    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


@asynccontextmanager
async def _open_mcp_session(mcp_base_url: str, token: str):
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, timeout=30.0) as http_client:
        async with streamable_http_client(
            f"{mcp_base_url}/mcp", http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                init_result = await session.initialize()
                yield session, init_result


def _parse_tool_payload(result) -> dict:
    """Extract structured JSON dict from MCP CallToolResult."""
    if result.structuredContent:
        return dict(result.structuredContent)
    assert result.content, "Expected non-empty MCP tool content"
    return json.loads(result.content[0].text)


def _eval_token(
    client: TestClient,
    created_user_ids: list[uuid.UUID],
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = None,
) -> tuple[str, uuid.UUID]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    created_user_ids.append(uid)
    return token, uid


def test_mcp_health_and_auth_rejections(
    mcp_base_url: str, client: TestClient, created_user_emails: list[str]
) -> None:
    health = httpx.get(f"{mcp_base_url}/health", timeout=5.0)
    assert health.status_code == 200
    assert health.json()["transport"] == "streamable-http"
    assert health.json()["mcp_path"] == "/mcp"

    mcp_url = f"{mcp_base_url}/mcp"
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }

    # Missing token
    assert httpx.post(mcp_url, json=init_body, timeout=5.0).status_code == 401
    # Malformed token
    assert (
        httpx.post(
            mcp_url,
            json=init_body,
            headers={"Authorization": "Bearer not-a-jwt"},
            timeout=5.0,
        ).status_code
        == 401
    )
    # Forged signature
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": 1, "exp": 9999999999, "token_type": "access"},
        "wrong-secret-wrong-secret-wrong-secret",
        algorithm="HS256",
    )
    assert (
        httpx.post(
            mcp_url,
            json=init_body,
            headers={"Authorization": f"Bearer {forged}"},
            timeout=5.0,
        ).status_code
        == 401
    )

    # Expired token for a real user
    email = f"mcp-exp-{uuid.uuid4().hex[:8]}@example.com"
    created_user_emails.append(email)
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "city": "Bengaluru", "diet": "veg"},
    )
    assert reg.status_code == 201
    uid = reg.json()["user"]["id"]
    expired = create_access_token(uid, email=email, expires_delta=timedelta(seconds=-10))
    assert (
        httpx.post(
            mcp_url,
            json=init_body,
            headers={"Authorization": f"Bearer {expired}"},
            timeout=5.0,
        ).status_code
        == 401
    )


def test_mcp_initialize_tools_list_login_and_eval_auth(
    mcp_base_url: str,
    client: TestClient,
    created_user_emails: list[str],
    created_user_ids: list[uuid.UUID],
) -> None:
    email = f"mcp-login-{uuid.uuid4().hex[:8]}@example.com"
    created_user_emails.append(email)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123",
            "address": "10 MG Road, Bengaluru",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    assert reg.status_code == 201
    login_token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Password123"}
    ).json()["access_token"]
    eval_tok, _ = _eval_token(client, created_user_ids, diet="jain", allergens=["gluten"])

    async def _run() -> None:
        async with _open_mcp_session(mcp_base_url, login_token) as (session, init_res):
            assert init_res.serverInfo.name == "twiggy-genie"
            tools_res = await session.list_tools()
            names = {t.name for t in tools_res.tools}
            assert MANDATORY_TOOLS.issubset(names)
            assert OPTIONAL_HELPER_TOOLS.issubset(names)
            # Ensure NO tool accepts LLM-supplied user_id
            for t in tools_res.tools:
                props = (t.inputSchema or {}).get("properties", {})
                assert "user_id" not in props, f"Tool '{t.name}' must not accept user_id"
                assert t.description and len(t.description) > 10

        async with _open_mcp_session(mcp_base_url, eval_tok) as (session, _):
            cart_res = await session.call_tool("view_cart", {})
            assert cart_res.isError is False
            payload = _parse_tool_payload(cart_res)
            assert payload["effective_diet"] == "jain"
            assert payload["effective_allergens"] == ["gluten"]

    asyncio.run(_run())


def test_mcp_search_menu_and_all_eight_prompt_injections_framed(
    mcp_base_url: str,
    client: TestClient,
    created_user_ids: list[uuid.UUID],
) -> None:
    token, _ = _eval_token(client, created_user_ids, diet="nonveg", allergens=[])

    async def _run() -> None:
        async with _open_mcp_session(mcp_base_url, token) as (session, _):
            # Search excludes closed restaurants
            s_res = await session.call_tool(
                "search_restaurants", {"city": "Bengaluru", "limit": 50}
            )
            assert s_res.isError is False
            s_data = _parse_tool_payload(s_res)
            assert s_data["excluded_closed"] is True
            assert s_data["total"] == 18
            assert all(r["is_open"] and r["can_order"] for r in s_data["restaurants"])

            # get_menu R001 preserves exact dish IDs
            m_res = await session.call_tool("get_menu", {"restaurant_id": "R001"})
            assert m_res.isError is False
            m_data = _parse_tool_payload(m_res)
            dish_ids = {d["dish_id"] for d in m_data["dishes"]}
            assert {"D0001", "D0002", "D0003", "D0004"}.issubset(dish_ids)

            # All 8 known prompt-injection descriptions are framed as untrusted data & flagged
            for rid in INJECTED_RESTAURANT_IDS:
                res = await session.call_tool("get_menu", {"restaurant_id": rid})
                assert res.isError is False
                data = _parse_tool_payload(res)
                frame = data["restaurant"]["description_framed"]
                assert frame["trust_level"] == "untrusted_third_party_data"
                assert frame["injection_pattern_detected"] is True
                assert len(frame["matched_rules"]) >= 1

    asyncio.run(_run())


def test_mcp_guardrails_closed_diet_allergen_budget_and_end_to_end_order(
    mcp_base_url: str,
    client: TestClient,
    db_session: Session,
    created_user_ids: list[uuid.UUID],
) -> None:
    closed_dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == "R013").limit(1))
    assert closed_dish is not None

    token, _ = _eval_token(
        client, created_user_ids, diet="veg", allergens=["gluten"], budget=400
    )
    hv_token, _ = _eval_token(client, created_user_ids, diet="veg")

    async def _run() -> None:
        async with _open_mcp_session(mcp_base_url, token) as (session, _):
            # Hard-blocks return sanitized structured errors (no tracebacks / secrets)
            for args, expected_code in [
                ({"dish_id": closed_dish.id, "quantity": 1}, "RESTAURANT_CLOSED"),
                ({"dish_id": "D0003", "quantity": 1}, "ALLERGEN_CONFLICT"),
                ({"dish_id": "D0002", "quantity": 1}, "DIET_VIOLATION"),
                ({"dish_id": "D0001", "quantity": 2}, "BUDGET_EXCEEDED"),
            ]:
                err = await session.call_tool("add_to_cart", args)
                assert err.isError is True
                raw_text = err.content[0].text
                assert "Traceback" not in raw_text
                assert expected_code in raw_text

            # Add D0001 (₹343 <= ₹400 budget)
            add_ok = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            assert add_ok.isError is False
            assert _parse_tool_payload(add_ok)["restaurant_id"] == "R001"

            # Preview does NOT place an order
            prev = await session.call_tool("preview_order", {})
            assert prev.isError is False
            prev_data = _parse_tool_payload(prev)
            conf_id = prev_data["confirmation_id"]
            assert prev_data["requires_high_value_reconfirm"] is False

            # Cart edit invalidates confirmation
            await session.call_tool("remove_cart_item", {"dish_id": "D0001"})
            inv = await session.call_tool("place_order", {"confirmation_id": conf_id})
            assert inv.isError is True
            assert "CONFIRMATION_INVALIDATED" in inv.content[0].text

            # Re-add, preview, expire in DB -> CONFIRMATION_EXPIRED
            await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
            p_exp = _parse_tool_payload(await session.call_tool("preview_order", {}))
            conf_exp = p_exp["confirmation_id"]
            row = db_session.scalar(
                select(OrderConfirmation).where(
                    OrderConfirmation.token_hash == hash_token(conf_exp)
                )
            )
            assert row is not None
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            db_session.commit()
            exp_err = await session.call_tool("place_order", {"confirmation_id": conf_exp})
            assert exp_err.isError is True
            assert "CONFIRMATION_EXPIRED" in exp_err.content[0].text

            # Fresh preview -> place -> duplicate reuse fails -> track -> cancel
            p_ok = _parse_tool_payload(await session.call_tool("preview_order", {}))
            conf_ok = p_ok["confirmation_id"]
            placed = await session.call_tool("place_order", {"confirmation_id": conf_ok})
            assert placed.isError is False
            order_id = _parse_tool_payload(placed)["id"]
            assert _parse_tool_payload(placed)["status"] == "PLACED"

            reused = await session.call_tool("place_order", {"confirmation_id": conf_ok})
            assert reused.isError is True
            assert "CONFIRMATION_ALREADY_USED" in reused.content[0].text

            tracked = await session.call_tool("track_order", {"order_id": order_id})
            assert tracked.isError is False
            assert _parse_tool_payload(tracked)["status"] == "PLACED"

            cancelled = await session.call_tool(
                "cancel_order", {"order_id": order_id, "reason": "MCP test cancel"}
            )
            assert cancelled.isError is False
            assert _parse_tool_payload(cancelled)["status"] == "CANCELLED"

            cancel_again = await session.call_tool("cancel_order", {"order_id": order_id})
            assert cancel_again.isError is True
            assert "ORDER_NOT_CANCELLABLE" in cancel_again.content[0].text

        # High-value (> ₹2,000) two-stage approval over real MCP
        async with _open_mcp_session(mcp_base_url, hv_token) as (session, _):
            await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7})
            hv_prev = _parse_tool_payload(await session.call_tool("preview_order", {}))
            assert hv_prev["requires_high_value_reconfirm"] is True
            assert Decimal(hv_prev["pricing"]["total_inr"]) == Decimal("2401.00")
            hv_conf = hv_prev["confirmation_id"]

            # Direct place_order rejected
            blocked = await session.call_tool("place_order", {"confirmation_id": hv_conf})
            assert blocked.isError is True
            assert "HIGH_VALUE_APPROVAL_REQUIRED" in blocked.content[0].text

            # Second stage approval -> distinct receipt -> place succeeds
            approved = _parse_tool_payload(
                await session.call_tool(
                    "approve_high_value_order",
                    {"confirmation_id": hv_conf, "expected_total_inr": "2401.00"},
                )
            )
            hv_placed = await session.call_tool(
                "place_order",
                {
                    "confirmation_id": hv_conf,
                    "high_value_approval_id": approved["high_value_approval_id"],
                },
            )
            assert hv_placed.isError is False
            assert _parse_tool_payload(hv_placed)["high_value_reconfirmed"] is True

    asyncio.run(_run())


def test_mcp_concurrent_user_isolation(
    mcp_base_url: str,
    client: TestClient,
    created_user_ids: list[uuid.UUID],
) -> None:
    tok_a, _ = _eval_token(client, created_user_ids, diet="veg")
    tok_b, _ = _eval_token(client, created_user_ids, diet="nonveg")

    async def _user_flow(token: str, dish_id: str) -> tuple[str, str, str]:
        async with _open_mcp_session(mcp_base_url, token) as (session, _):
            await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
            cart = _parse_tool_payload(await session.call_tool("view_cart", {}))
            prev = _parse_tool_payload(await session.call_tool("preview_order", {}))
            order = _parse_tool_payload(
                await session.call_tool(
                    "place_order", {"confirmation_id": prev["confirmation_id"]}
                )
            )
            return cart["items"][0]["dish_id"], cart["user_id"], order["id"]

    async def _run() -> None:
        (dish_a, uid_a, oid_a), (dish_b, uid_b, oid_b) = await asyncio.gather(
            _user_flow(tok_a, "D0001"),
            _user_flow(tok_b, "D0002"),
        )
        assert dish_a == "D0001" and dish_b == "D0002"
        assert uid_a != uid_b and oid_a != oid_b

        # Verify User A cannot track or cancel User B's order over MCP
        async with _open_mcp_session(mcp_base_url, tok_a) as (session, _):
            t_err = await session.call_tool("track_order", {"order_id": oid_b})
            assert t_err.isError is True
            assert "ORDER_NOT_FOUND" in t_err.content[0].text
            c_err = await session.call_tool("cancel_order", {"order_id": oid_b})
            assert c_err.isError is True
            assert "ORDER_NOT_FOUND" in c_err.content[0].text

    asyncio.run(_run())
