# Twiggy Genie — API Reference (Phases 2 & 3)

Base URL: `http://127.0.0.1:8000`  
Interactive OpenAPI docs: `/docs` · `/redoc`  
Streamable HTTP MCP server (`http://127.0.0.1:8001/mcp`): see [MCP.md](MCP.md).  
Gemini AI Agent (`POST /api/v1/agent/chat`, `/stream`, conversations, live order tracking SSE `GET /api/v1/orders/{order_id}/stream`): see [AGENT.md](AGENT.md).  
React Frontend (`http://127.0.0.1:5173`): see [FRONTEND.md](FRONTEND.md).

---

## Health

- `GET /health` (and `GET /api/v1/health`) — DB connectivity + seeded restaurant/dish counts.

---

## Evaluation Token

### `POST /api/eval/token`
Creates a fresh isolated evaluation user and returns `{"token": "<jwt>"}` usable on REST APIs and Phase 4 MCP. Rate-limited per IP (`EVAL_TOKEN_RATE_LIMIT_PER_MIN`, default `120/min`, HTTP `429` + `Retry-After`).
- Request: `{"diet": "veg|jain|eggetarian|nonveg", "allergens": [...], "city": "...", "budget": 400}`
- Eval users cannot weaken `diet` or remove `allergens` via `PUT /api/v1/profile` (`403 Forbidden`).

---

## Authentication & Profile

- `POST /api/v1/auth/register` (`201`) — Argon2id hash, creates user + profile + empty cart, returns JWT (concurrent duplicates → `409`).
- `POST /api/v1/auth/login` (`200`) — verifies Argon2id password, returns expiring JWT.
- `GET /api/v1/auth/me` (Auth) — user + profile (never exposes password hash).
- `GET /api/v1/profile` / `PUT /api/v1/profile` (Auth) — profile CRUD; relevant changes (`diet`, `allergens`, `default_budget_inr`, `city`, `address`, `lat`, `lng`) immediately invalidate open order confirmations; symmetric `lat`/`lng` required (`422`).

---

## Catalog APIs

- `GET /api/v1/restaurants` — filters: `city`, `cuisine`, `search`, `diet`, `exclude_allergens`/`allergen`, `price_band`, `max_price`, `min_rating`, `min_spice`/`max_spice` (`0..5`), `max_eta_minutes`, `include_closed` (default `false`), `limit`, `offset`.
- `GET /api/v1/restaurants/{restaurant_id}` — includes `is_open`, `can_order`, `data_trust_notice`.
- `GET /api/v1/restaurants/{restaurant_id}/menu` — exact dish IDs (`D0001`–`D3000`), ETA breakdown, strict diet/allergen enforcement.
- `GET /api/v1/dishes/search` — cross-restaurant search with combined filters (`min_price <= max_price`, `min_spice <= max_spice`, SQL wildcard escaping).
- `GET /api/v1/dishes/{dish_id}` — single dish by exact dataset ID.

---

## Cart Management (Auth Required, Per-User Isolated)

All pricing uses exact dataset `Dish.price` with `Decimal(0.01)` (`delivery_fee_inr=0.00`, `gst_inr=0.00` by default). Every cart mutation increments `cart.version` and **invalidates all open order confirmations**.

- `GET /api/v1/cart` — returns typed `CartResponse` (items, pricing, effective constraints, ETA).
- `POST /api/v1/cart/items` (`201`) — `{dish_id, quantity (1..50), replace_cart (bool), max_budget_inr?, extra_diet?, extra_allergens?}`.
  - Hard-blocks closed restaurants (`409 RESTAURANT_CLOSED`), allergen conflicts (`400 ALLERGEN_CONFLICT`), diet violations (`400 DIET_VIOLATION`), invalid dish ID (`404`), invalid quantity (`422`), budget overrun (`400 BUDGET_EXCEEDED`), and cross-restaurant cart conflict unless `replace_cart=true` (`409 RESTAURANT_CONFLICT`).
  - Persists tightened request constraints (`active_budget_inr`, `active_diet`, `active_allergens`) on the cart.
- `PATCH /api/v1/cart/items/{dish_id}` — `{quantity}` (1..50), revalidates safety & budget.
- `PUT /api/v1/cart/items/{dish_id}/replace` — `{new_dish_id, quantity?}`, enforces exact IDs, single-restaurant rule, safety & budget.
- `DELETE /api/v1/cart/items/{dish_id}` — removes item; resets `restaurant_id` if cart becomes empty.
- `DELETE /api/v1/cart` — empties cart and clears request-scoped cart constraints.

---

## Order Confirmation, High-Value Approval & Placement (Auth Required)

### `POST /api/v1/orders/preview` (`200`)
Creates a **5-minute**, single-use, CSPRNG `confirmation_id` (stored SHA-256 hashed) bound to user, cart, snapshot hash, profile hash, quoted total, and delivery address. **Never places an order.**
- If `total_inr <= ₹2,000`: `confirmation_state = "PREVIEWED"`.
- If `total_inr > ₹2,000`: `confirmation_state = "AWAITING_HIGH_VALUE_APPROVAL"`, `requires_high_value_reconfirm = true`.

### `POST /api/v1/orders/confirmations/{confirmation_id}/approve-high-value` (`200`)
Separate second server-side approval stage required for orders > ₹2,000.
- Request: `{"expected_total_inr": "2401.00"}` (must match quoted total exactly, else `409 TOTAL_MISMATCH`).
- Returns distinct `high_value_approval_id` (stored SHA-256 hashed) and transitions state to `"HIGH_VALUE_APPROVED"`.

### `POST /api/v1/orders` (`201`)
Atomically locks `order_confirmations` + `carts` (`SELECT ... FOR UPDATE`), validates unused/unexpired/uninvalidated token, cart & profile hashes, live open status, diet, allergens, price, and budget.
- Request: `{"confirmation_id": "...", "high_value_approval_id": "..." (required if > ₹2,000)}`
- Creates immutable `Order`/`OrderItem` snapshots with `status = "PLACED"`, marks token used, and clears cart.
- Error codes: `404 CONFIRMATION_NOT_FOUND`, `409 CONFIRMATION_ALREADY_USED`, `409 CONFIRMATION_INVALIDATED`, `410 CONFIRMATION_EXPIRED`, `409 HIGH_VALUE_APPROVAL_REQUIRED`, `409 INVALID_HIGH_VALUE_APPROVAL`, `409 PRICE_CHANGED`.

---

## Order Lifecycle Tracking & Cancellation (Auth Required)

Lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (+ `CANCELLED` from `PLACED`/`ACCEPTED` only). Transitions advance automatically from `placed_at` on read/cancel (restart-safe).

- `GET /api/v1/orders` — lists only the authenticated user's orders (synced live).
- `GET /api/v1/orders/{order_id}` — returns order + full `timeline` timestamps + `can_cancel` (`404` for other users' orders).
- `POST /api/v1/orders/{order_id}/cancel` — `{reason?}`; allowed only in `PLACED`/`ACCEPTED` (`409 ORDER_NOT_CANCELLABLE` otherwise).
