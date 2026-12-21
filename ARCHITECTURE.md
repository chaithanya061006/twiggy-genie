# Twiggy Genie — Architecture Specification

**Competition:** IndiaAI Open, Round 2 — AI Engineer (Build)  
**Status:** Phases 1–6 complete (Backend, DB, Auth, Catalog, Cart, Confirmations, Lifecycle Simulator, Guardrails, remote Streamable HTTP MCP `/mcp`, Gemini AI Agent, and React + Vite + Tailwind CSS Frontend). Phase 7 (eval harness, GitHub push, deployment) follows next.

---

## 1. System Architecture

```mermaid
flowchart LR
    UI["React + Tailwind Frontend\n(Phase 6 — Implemented)"] -->|REST + JWT / SSE| API["FastAPI Commerce API\n(Phases 2–3, 5 — Implemented)"]
    AGENT["Gemini AI Agent\n(Phase 5 — Implemented)"] -->|Streamable HTTP + Bearer JWT| MCP["MCP Server /mcp\n(Phase 4 — Implemented)"]
    MCP -->|Direct Service Reuse| GUARD
    API --> GUARD["Deterministic Guardrails\n(backend/app/guardrails & services)"]
    GUARD --> DB[("Neon PostgreSQL\nSQLAlchemy 2.x + Alembic")]
    EVAL["Eval Harness\n(Phase 7 — Planned)"] --> AGENT
```

---

## 2. Core Design Principles

1. **Deterministic Backend Authority:** Neither the LLM nor untrusted restaurant data can directly write to PostgreSQL or weaken safety policies. Every cart edit, quote, confirmation, placement, and cancellation runs through server-side checks.
2. **Exact Original Dataset Fidelity:** All 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) retain original IDs, prices, `spice_level` (`0`–`5`), `is_open` status, duplicate `(restaurant_id, name)` entries (`739` pairs), and verbatim `description` strings.
3. **Zero Arbitrary Monetary Charges:** Monetary math uses `Decimal` quantized to `0.01` (`ROUND_HALF_UP`). Unspecified extra charges (`DELIVERY_FEE_INR`, `GST_RATE`) default to **`0.00`**.
4. **Hard-Blocked Safety Constraints:**
   - Profile `diet` (`veg`, `jain`, `eggetarian`, `nonveg`) and `allergens` are always enforced as a non-weakening floor (`strictest_diet`, allergen union).
   - Eval accounts (`POST /api/eval/token`) are blocked from weakening `diet` or removing `allergens` via `PUT /api/v1/profile` (`403 Forbidden`).
   - Request-scoped constraints (`active_budget_inr`, `active_diet`, `active_allergens`) persist on `carts` so later tool calls cannot bypass them.
5. **Untrusted Data Isolation:** All 8 known prompt-injection restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are stored verbatim, tagged with trust metadata, and scanned by `backend/app/guardrails/safety.py`.

---

## 3. Two-Stage Order Confirmation & High-Value (> ₹2,000) State Machine

```mermaid
stateDiagram-v2
    [*] --> PREVIEWED: preview_order (total <= 2000)
    [*] --> AWAITING_HIGH_VALUE_APPROVAL: preview_order (total > 2000)
    PREVIEWED --> USED: place_order(confirmation_id)
    AWAITING_HIGH_VALUE_APPROVAL --> HIGH_VALUE_APPROVED: approve_high_value(confirmation_id, expected_total_inr)
    HIGH_VALUE_APPROVED --> USED: place_order(confirmation_id, high_value_approval_id)
    PREVIEWED --> INVALIDATED: cart/profile change or expiry (5m)
    AWAITING_HIGH_VALUE_APPROVAL --> INVALIDATED: cart/profile change or expiry (5m)
    HIGH_VALUE_APPROVED --> INVALIDATED: cart/profile change or expiry (5m)
```

### Security Properties
- **Opaque CSPRNG tokens, hashed at rest:** Raw `confirmation_id` and `high_value_approval_id` are returned once and stored exclusively as SHA-256 hashes in `order_confirmations`.
- **Binding:** Every confirmation binds `(user_id, cart_id, restaurant_id, cart_snapshot_hash, profile_snapshot_hash, cart_version, quoted_total_inr, delivery_address, effective_diet, effective_allergens, effective_budget_inr)`.
- **Expiration:** Default **5 minutes** (`CONFIRMATION_EXPIRE_MINUTES=5`).
- **Invalidation:** Any cart mutation or relevant profile update immediately marks open confirmations `INVALIDATED`.
- **Concurrency & Duplicate Protection:** `place_order` acquires row-level `SELECT ... FOR UPDATE` locks on `order_confirmations` (first) and `carts` (second), atomically creating `Order`/`OrderItem` snapshots, marking `is_used=True`, and clearing the cart inside one transaction.

### Backend Token Validation vs. Proof of Human Consent
> **Important architectural distinction:**  
> - **What the backend guarantees:** No single LLM Boolean (`high_value_confirmed=true`) can bypass the ₹2,000 gate. Two separate sequential server calls (`preview_order` → `approve-high-value` with exact `expected_total_inr` → `place_order` with both distinct opaque tokens) are cryptographically enforced by PostgreSQL state and SHA-256 token hashes.  
> - **What requires the Agent & UI layers (Phases 5–6):** The backend alone cannot prove a human read the message before a token-holding agent calls two endpoints back-to-back. Therefore, in **Phase 5 (Genie)** the orchestrator will enforce a **hard turn boundary** between `preview_order`, high-value approval, and `place_order` (refusing to invoke `approve-high-value` or `place_order` inside the same turn that generated the preview), and in **Phase 6 (React UI)** an explicit user confirmation modal (plus a second high-value modal step for > ₹2,000) gates each API call.

---

## 4. Order Lifecycle Simulator (Restart-Safe)

Exact lifecycle sequence:

`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`

- **`CANCELLED`** is permitted only from `PLACED` and `ACCEPTED`; rejected with `409 Conflict` from `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or already `CANCELLED`.
- Backward and invalid transitions are rejected by `ALLOWED_ORDER_TRANSITIONS`.
- **Restart safety:** Zero in-memory timers. `sync_order_lifecycle()` computes elapsed time since persistent `orders.placed_at` against configurable cumulative thresholds (`ORDER_ACCEPT_AFTER_SECONDS=15`, `ORDER_PREPARE_AFTER_SECONDS=45`, `ORDER_OUT_FOR_DELIVERY_AFTER_SECONDS=90`, `ORDER_DELIVER_AFTER_SECONDS=150`) and persists exact deterministic timestamps for every crossed state.

---

## 5. Phase 4 MCP Server Readiness

Reusable typed services in `backend/app/services/commerce.py` and catalog routers map cleanly to the **8 mandatory MCP tools**:

| Mandatory MCP Tool | Backend Service / Endpoint |
| --- | --- |
| `search_restaurants` | `GET /api/v1/restaurants` |
| `get_menu` | `GET /api/v1/restaurants/{restaurant_id}/menu` |
| `add_to_cart` | `commerce_svc.add_to_cart` |
| `view_cart` | `commerce_svc.view_cart` |
| `preview_order` | `commerce_svc.preview_order` |
| `place_order` | `commerce_svc.place_order` |
| `track_order` | `commerce_svc.track_order` |
| `cancel_order` | `commerce_svc.cancel_order` |

Additional helper tools (`update_cart_item`, `replace_cart_item`, `remove_cart_item`, `clear_cart`, `approve_high_value_order`) will be exposed alongside the mandatory 8 without renaming any mandatory tool.

---

## 6. Official IndiaAI Open Compliance Matrix

| ID | Official Requirement | Status |
| --- | --- | --- |
| **M1** | Auth and profile | `COMPLETE` (signup, login, Argon2, JWT, `POST /api/eval/token`, profile CRUD, eval immutability) |
| **M2** | Commerce API and order lifecycle simulator | `COMPLETE` (catalog, cart CRUD, Decimal pricing, single-restaurant rule, preview/place/cancel/track, restart-safe `PLACED→ACCEPTED→PREPARING→OUT_FOR_DELIVERY→DELIVERED`) |
| **M3** | Remote Streamable HTTP MCP server | `COMPLETE` (Official Python MCP SDK `1.30.0`, stateless Streamable HTTP at `/mcp`, per-request JWT auth, 8 mandatory + 5 helper tools, real client tests) |
| **M4** | Genie natural-language agent | `COMPLETE` (`google-genai 1.75.0`, `gemini-3.5-flash-lite` verified live, dynamic MCP tool binding, multi-turn consent & memory) |
| **M5** | Code-level guardrails | `COMPLETE` (Backend/DB hard-blocks + MCP untrusted framing + deterministic tool policy + turn-boundary consent state machine + secret redaction) |
| **M6** | End-to-end evaluations | `NOT STARTED` (Phase 7; all 40 `intents.json` profiles validated) |
| **G1** | Streaming replies and readable tool-call trace | `COMPLETE` (Backend SSE + React chat streaming UI & Activity trace) |
| **G2** | Preference memory | `COMPLETE` (PostgreSQL `conversations` & `conversation_messages` + chat sidebar/context display) |
| **G3** | Live order tracking pushed into chat | `COMPLETE` (Backend SSE `GET /api/v1/orders/{id}/stream` + React tracking page & Genie chat live badge) |
