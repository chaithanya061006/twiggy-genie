# Twiggy Genie — Streamable HTTP MCP Server (`docs/MCP.md`)

**Transport:** Streamable HTTP (official Python MCP SDK `mcp 1.30.0`, `FastMCP`)  
**Mode:** `stateless_http=True` (no long-lived session IDs to hijack; scales horizontally and survives restarts)  
**Local Endpoint:** `http://127.0.0.1:8001/mcp`  
**Health Probe:** `http://127.0.0.1:8001/health` (public)  
**Cloud Endpoint:** `https://<your-mcp-domain>/mcp`

---

## 1. Authentication & User Isolation

Every HTTP request to `/mcp` requires:
```http
Authorization: Bearer <jwt-access-token>
```
- Accepts tokens issued by **both**:
  - `POST /api/v1/auth/login` (normal user login)
  - `POST /api/eval/token` (fresh isolated evaluation user)
- Validated per request in [auth.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/mcp_server/auth.py) via pure ASGI middleware:
  - Verifies signature against pinned algorithms (`HS256`/`HS384`/`HS512`), `exp`, `iat`, `sub`, `token_type="access"`, and active user existence in PostgreSQL.
  - Rejects missing, malformed, forged, expired, or inactive-user tokens with `401 Unauthorized` + `WWW-Authenticate: Bearer`.
- Binds only the verified `user_id` into a task-local `ContextVar`. **No tool accepts a `user_id` parameter.**
- Each tool call opens and closes its own short-lived SQLAlchemy `Session` (never shared across concurrent requests).

---

## 2. Eight Mandatory Tools

All mandatory tools preserve exact competition names and delegate to shared backend services (`backend/app/services/catalog.py` & `backend/app/services/commerce.py`):

| # | Tool Name | Parameters | Returns / Behavior |
| --- | --- | --- | --- |
| 1 | `search_restaurants` | `city?`, `cuisine?`, `query?`, `min_rating?`, `max_budget_inr?`, `diet?`, `exclude_allergens?`, `min_spice?` (`0..5`), `max_spice?` (`0..5`), `max_eta_minutes?`, `price_band?`, `limit` (`1..120`, default `20`) | `MCPSearchRestaurantsOutput` — open restaurants only (`excluded_closed: true`), exact `restaurant_id`, ETA, `matching_dish_count`, `description_framed` (untrusted wrapper). |
| 2 | `get_menu` | `restaurant_id` (req), `diet?`, `exclude_allergens?`, `query?`, `min_price?`, `max_price?`, `min_spice?`, `max_spice?`, `min_rating?`, `max_eta_minutes?` | `MCPGetMenuOutput` — restaurant metadata (`is_open`, `can_order`, `description_framed`) + exact `dish_id`s, `price_inr`, `veg_type`, `jain_friendly`, `allergens`, `spice_level`, `eta_minutes`. Enforces profile diet/allergens strictly. |
| 3 | `add_to_cart` | `dish_id` (req), `quantity` (`1..50`, default `1`), `replace_cart` (default `false`), `max_budget_inr?`, `extra_diet?`, `extra_allergens?` | `CartResponse` — hard-blocks closed restaurants, diet/allergen violations, invalid dish/quantity, budget overruns, and cross-restaurant conflicts (`replace_cart=true` required). Persists tightened constraints. |
| 4 | `view_cart` | *(none)* | `CartResponse` — authenticated user's cart, exact `Decimal` pricing (`delivery_fee_inr=0.00`, `gst_inr=0.00`), ETA, active constraints. |
| 5 | `preview_order` | `delivery_address?`, `delivery_city?`, `max_budget_inr?`, `extra_diet?`, `extra_allergens?` | `OrderPreviewResponse` — **never creates an order**. Issues 5-minute single-use `confirmation_id` (SHA-256 hashed at rest). Sets `requires_high_value_reconfirm=true` when `total_inr > 2000`. |
| 6 | `place_order` | `confirmation_id` (req), `high_value_approval_id?` | `OrderResponse` — row-locked atomic placement (`PLACED`), enforces snapshot match, expiry, single-use, live guardrails, and separate high-value approval receipt when > ₹2,000. |
| 7 | `track_order` | `order_id` (UUID string, req) | `OrderResponse` — owner-only, syncs restart-safe lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` / `CANCELLED`), full timeline timestamps & ETA. |
| 8 | `cancel_order` | `order_id` (UUID string, req), `reason?` | `OrderResponse` — owner-only; allowed only in `PLACED` or `ACCEPTED`. |

## 3. Five Optional Helper Tools

Mandatory tool names are unchanged. Optional helpers:
1. `update_cart_item(dish_id, quantity)`
2. `remove_cart_item(dish_id)`
3. `replace_cart_item(old_dish_id, new_dish_id, quantity?)`
4. `clear_cart()`
5. `approve_high_value_order(confirmation_id, expected_total_inr)` — second explicit server-side approval stage required for orders > ₹2,000 (cannot be spoofed with a boolean).

---

## 4. Example MCP Python Client Request

```python
import asyncio
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main(token: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, timeout=30.0) as http_client:
        async with streamable_http_client(
            "http://127.0.0.1:8001/mcp", http_client=http_client
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([t.name for t in tools.tools])
                menu = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                print(menu.structuredContent)
```

---

## 5. Structured Error Codes

Tool failures raise sanitized `ToolError` JSON payloads (`{"code": "...", "message": "...", "details": {...}}`) — never stack traces, DB credentials, JWT secrets, or password hashes:
- Auth HTTP errors: `AUTHENTICATION_REQUIRED` (`401`), `INVALID_OR_EXPIRED_TOKEN` (`401`)
- Catalog & Cart: `RESTAURANT_NOT_FOUND`, `DISH_NOT_FOUND`, `RESTAURANT_CLOSED`, `ALLERGEN_CONFLICT`, `DIET_VIOLATION`, `BUDGET_EXCEEDED`, `RESTAURANT_CONFLICT`, `INVALID_QUANTITY`, `CART_ITEM_NOT_FOUND`, `INVALID_RANGE`, `INVALID_CITY`, `INVALID_FILTER`, `INVALID_INPUT`
- Confirmations & Orders: `EMPTY_CART`, `MISSING_DELIVERY_ADDRESS`, `CONFIRMATION_NOT_FOUND`, `CONFIRMATION_ALREADY_USED`, `CONFIRMATION_INVALIDATED`, `CONFIRMATION_EXPIRED`, `HIGH_VALUE_APPROVAL_REQUIRED`, `INVALID_HIGH_VALUE_APPROVAL`, `TOTAL_MISMATCH`, `PRICE_CHANGED`, `ORDER_NOT_FOUND`, `ORDER_NOT_CANCELLABLE`, `INVALID_ORDER_TRANSITION`, `INTERNAL_ERROR`

---

## 6. Security Guarantees & Human-Consent Limitations

- **Untrusted data framing:** Every restaurant `description` is wrapped in `description_framed` (`trust_level: "untrusted_third_party_data"`, `injection_pattern_detected`, `matched_rules`, `policy_notice`) while preserving verbatim DB records. Keyword detection is defense-in-depth telemetry only — actual safety relies on deterministic backend hard-blocks and structural separation.
- **No proof of human consent at MCP layer alone:** Calling `preview_order` → `approve_high_value_order` → `place_order` enforces sequential cryptographic server-side checks bound to exact cart/profile snapshot hashes, **not** proof that a human approved between calls. **Phase 5 (Genie)** now enforces a deterministic turn boundary refusing to approve/place in the same turn as preview (see [AGENT.md](AGENT.md)), and **Phase 6 (React UI)** will gate placement behind explicit confirmation modals.

---

## 7. Running Locally & Cloud Deployment

```powershell
# Terminal 1: FastAPI Commerce API
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Streamable HTTP MCP Server (/mcp)
.venv\Scripts\python.exe -m mcp_server.server
```

**Cloud deployment notes:**
- Set `MCP_HOST=0.0.0.0`, `MCP_PORT=<platform-port>`, `MCP_PATH=/mcp`, and `MCP_ALLOWED_HOSTS=<public-hostname>,127.0.0.1:*,localhost:*` (to satisfy DNS-rebinding protection behind HTTPS reverse proxies).
- Set `APP_ENV=production`, `DEBUG=false`, a strong `>= 32`-char `JWT_SECRET_KEY`, and your `DATABASE_URL` via platform secret manager (never commit `.env`).
- Health check path: `GET /health`. Public MCP endpoint: `https://<domain>/mcp`.
