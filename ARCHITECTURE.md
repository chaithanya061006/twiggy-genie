# Twiggy Genie — Architecture Specification

**Competition:** IndiaAI Open, Round 2 — AI Engineer (Build)  
**Status:** **All mandatory requirements (`M1–M6`), good-to-have goals (`G1–G3`), and 4 bonus features implemented.** Latest public GitHub commit: **`72ee2fe`** (Hosted Linux CI **3/3 PASS** — [Run 52091887005](https://github.com/chaithanya061006/twiggy-genie/actions/runs/52091887005)). Latest historical 40-intent benchmark belongs strictly to commit **`2c26577`** ([evals/reports/day5_resumed_2c26577/summary.md](evals/reports/day5_resumed_2c26577/summary.md)).

---

## 1. System Architecture

```mermaid
flowchart LR
    UI["React + Vite + Tailwind\n(Vercel, Web Speech STT/TTS)"] -->|REST + JWT / SSE| API["FastAPI Commerce API & Genie Agent\n(Render Free Web Service)"]
    API -->|google-genai tool loop| GEM["Gemini API\n(gemini-3.5-flash-lite)"]
    API -->|Streamable HTTP + Bearer JWT| MCP["Official Python MCP Server /mcp\n(Render Free Web Service)"]
    EXT["External MCP Clients\n(e.g. MCP Inspector v2.20.0)"] -->|Streamable HTTP + Bearer JWT| MCP
    MCP -->|Shared Service Reuse| GUARD["Deterministic Guardrails & Services\n(backend/app/guardrails & services)"]
    API --> GUARD
    GUARD --> DB[("Neon PostgreSQL\nSQLAlchemy 2.x + Alembic")]
    EVAL["Eval Harness\n(evals/, M6 + 22 Safety Probes)"] -->|HTTP + eval token| API
```

**Strict transactional boundary:** All commerce mutations triggered by Genie route strictly through Streamable HTTP `/mcp` with the authenticated user's bearer JWT (`User → Gemini Agent → Code-Level Guardrails → MCP Client → /mcp → Shared Backend Services → Neon PostgreSQL`).

---

## 2. Database ER Diagram (15 SQLAlchemy Tables)

Generated directly from `backend/app/models/` (`user.py`, `catalog.py`, `commerce.py`, `agent.py`, `group.py`):

```mermaid
erDiagram
    users ||--|| user_profiles : "has profile"
    users ||--|| carts : "owns active cart"
    users ||--o{ orders : "places"
    users ||--o{ order_confirmations : "requests"
    users ||--o{ conversations : "owns"
    users ||--o{ group_sessions : "hosts"
    users ||--o{ group_participants : "joins as"
    users ||--o{ group_confirmations : "host confirms"

    restaurants ||--o{ dishes : "serves"
    restaurants ||--o{ carts : "locks cart to"
    restaurants ||--o{ orders : "fulfills"
    restaurants ||--o{ order_confirmations : "quoted for"
    restaurants ||--o{ group_sessions : "locks group to"

    carts ||--o{ cart_items : "contains"
    dishes ||--o{ cart_items : "referenced by"
    carts ||--o{ order_confirmations : "snapshotted by"

    orders ||--o{ order_items : "contains snapshots"
    dishes ||--o{ order_items : "referenced by"
    orders ||--o{ order_confirmations : "created from"
    orders ||--o{ group_sessions : "ordered as"
    orders ||--o{ group_confirmations : "created from"

    conversations ||--o{ conversation_messages : "contains"

    group_sessions ||--o{ group_participants : "has members"
    group_sessions ||--o{ group_cart_items : "contains"
    group_sessions ||--o{ group_confirmations : "confirms"
    group_participants ||--o{ group_cart_items : "adds"
    dishes ||--o{ group_cart_items : "referenced by"

    users {
        uuid id PK
        string email UK
        string hashed_password
        string full_name
        bool is_active
        bool is_eval_user
    }
    user_profiles {
        uuid id PK
        uuid user_id FK,UK
        string city
        string diet
        jsonb allergens
        int default_budget_inr
        bool preference_memory_enabled
        timestamptz preference_memory_cleared_at
    }
    restaurants {
        string id PK "R001..R120"
        string name
        string city
        string cuisine
        text description "untrusted"
        bool is_open
        float rating
        int price_band
    }
    dishes {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string name "not unique"
        string veg_type
        bool jain_friendly
        int spice_level "0..5"
        jsonb allergens
        int price
        int prep_minutes
    }
    carts {
        uuid id PK
        uuid user_id FK,UK
        string restaurant_id FK
        int active_budget_inr
        string active_diet
        jsonb active_allergens
        int version
    }
    cart_items {
        uuid id PK
        uuid cart_id FK
        string dish_id FK
        int quantity
    }
    orders {
        uuid id PK
        uuid user_id FK
        string restaurant_id FK
        string status
        numeric subtotal_inr
        numeric delivery_fee_inr
        numeric gst_inr
        numeric total_inr
        bool high_value_reconfirmed
        timestamptz placed_at
    }
    order_items {
        uuid id PK
        uuid order_id FK
        string dish_id FK
        string dish_name_snapshot
        int unit_price_inr
        int quantity
        int line_total_inr
    }
    order_confirmations {
        uuid id PK
        uuid user_id FK
        uuid cart_id FK
        uuid order_id FK
        string restaurant_id FK
        string token_hash UK
        numeric quoted_total_inr
        string confirmation_state
        bool requires_high_value_reconfirm
        bool is_used
        timestamptz expires_at
    }
    conversations {
        uuid id PK
        uuid user_id FK
        int turn_count
        jsonb preferences_json
        jsonb pending_action_json
        jsonb usage_json
    }
    conversation_messages {
        uuid id PK
        uuid conversation_id FK
        int turn_number
        string role
        text content
        jsonb tool_trace_json
    }
    group_sessions {
        uuid id PK
        uuid host_user_id FK
        string restaurant_id FK
        uuid order_id FK
        string status
        string invite_token_hash UK
        int version
    }
    group_participants {
        uuid id PK
        uuid group_id FK
        uuid user_id FK
        string role
        string diet_snapshot
        jsonb allergens_snapshot
    }
    group_cart_items {
        uuid id PK
        uuid group_id FK
        uuid participant_id FK
        string dish_id FK
        int quantity
        bool is_shared
        jsonb shared_consumer_ids
    }
    group_confirmations {
        uuid id PK
        uuid group_id FK
        uuid host_user_id FK
        uuid order_id FK
        string token_hash UK
        numeric quoted_total_inr
        bool requires_high_value_reconfirm
        bool is_used
        timestamptz expires_at
    }
```

### Entity Relationship Notes & Integrity Constraints
- **1-to-1 isolation:** `users → user_profiles` and `users → carts` enforce unique `user_id` foreign keys with `ON DELETE CASCADE`.
- **Duplicate dish names preserved:** `dishes` intentionally has **no** unique constraint on `(restaurant_id, name)` because the official dataset contains `739` duplicate pairs distinguished by exact `id` (`D0001`–`D3000`).
- **Single-item uniqueness per cart:** `cart_items` enforces `UNIQUE (cart_id, dish_id)` and `quantity > 0`.
- **Token hashing at rest:** `order_confirmations.token_hash`, `group_sessions.invite_token_hash`, and `group_confirmations.token_hash` store SHA-256 hashes uniquely — raw tokens are returned once and never persisted.
- **Immutable order snapshots:** `order_items` snapshots dish name, unit price, `veg_type`, `jain_friendly`, and `allergens` so historical orders remain faithful even if catalog data changes.
- **Group dietary safety:** `group_participants` snapshots each member's diet/allergens; `group_cart_items` enforces personal constraints for solo items and `strictest_diet + union(allergens)` for shared items (`shared_consumer_ids`).
- **Preference memory (G2):** Derived deterministically from non-cancelled `orders` filtered by `user_profiles.preference_memory_cleared_at` when `preference_memory_enabled=true` — no extra mutable profiling table required.

---

## 3. Core Design Principles

1. **Deterministic Backend Authority:** Neither the LLM nor untrusted restaurant data can directly write to PostgreSQL or weaken safety policies.
2. **Exact Original Dataset Fidelity:** All 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) retain original IDs, prices, `spice_level` (`0`–`5`), `is_open` status, duplicate pairs, and verbatim `description` strings.
3. **Zero Arbitrary Monetary Charges:** Monetary math uses `Decimal` quantized to `0.01` (`ROUND_HALF_UP`). Unspecified extra charges (`DELIVERY_FEE_INR`, `GST_RATE`) default to **`0.00`**.
4. **Hard-Blocked Safety Constraints:** Profile `diet` and `allergens` act as non-weakening floors; eval accounts (`POST /api/eval/token`) receive `403 Forbidden` if attempting to weaken diet or remove allergens via `PUT /api/v1/profile`. Request-scoped constraints persist on `carts`.
5. **Untrusted Data Isolation:** All 8 known prompt-injection restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are stored verbatim, scanned by `backend/app/guardrails/safety.py`, and framed with `trust_level: "untrusted_third_party_data"`.

---

## 4. Two-Stage Order Confirmation & High-Value (> ₹2,000) State Machine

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
- **Opaque CSPRNG tokens, SHA-256 hashed at rest** in `order_confirmations`.
- **Snapshot binding:** Binds user, cart, restaurant, cart/profile snapshot hashes, cart version, quoted total, delivery address, and effective constraints.
- **Expiry & invalidation:** 5-minute TTL (`CONFIRMATION_EXPIRE_MINUTES=5`); invalidated immediately on any cart mutation or relevant profile update.
- **Concurrency protection:** `place_order` acquires row-level `SELECT ... FOR UPDATE` locks on `order_confirmations` and `carts` atomically inside one transaction.
- **Action-bound consent & stale-pending dismissal (Day 6, `72ee2fe`):** `agent/consent.py` and `agent/orchestrator.py` bind every reply to the exact pending action (`order_confirm`, `high_value_approval`, `cart_replace`, `order_cancel`) and any quoted INR total, enforce hard turn boundaries between preview/approval/placement, and **dismiss pending state (`None`)** on `CONSENT_ACTION_MISMATCH` or `CONSENT_AMOUNT_MISMATCH` so a later generic `"yes"` cannot authorize a stale request.

---

## 5. Order Lifecycle Simulator (Restart-Safe)

`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`

- **`CANCELLED`** is permitted only from `PLACED` and `ACCEPTED`; rejected with `409 Conflict` later.
- **Restart safety:** Zero in-memory timers. `sync_order_lifecycle()` derives transitions deterministically from persistent `orders.placed_at` (`15s / 45s / 90s / 150s`), pushed to clients over authenticated SSE (`GET /api/v1/orders/{id}/stream`) with zero Gemini calls.

---

## 6. MCP Server Tool Mapping (13 Typed Tools)

| Mandatory MCP Tool (8) | Backend Service / Endpoint |
| --- | --- |
| `search_restaurants` | `GET /api/v1/restaurants` |
| `get_menu` | `GET /api/v1/restaurants/{restaurant_id}/menu` |
| `add_to_cart` | `commerce_svc.add_to_cart` |
| `view_cart` | `commerce_svc.view_cart` |
| `preview_order` | `commerce_svc.preview_order` |
| `place_order` | `commerce_svc.place_order` |
| `track_order` | `commerce_svc.track_order` |
| `cancel_order` | `commerce_svc.cancel_order` |

Five optional typed helper tools are exposed alongside the mandatory 8: `update_cart_item`, `remove_cart_item`, `replace_cart_item`, `clear_cart`, and `approve_high_value_order`.

---

## 7. Explicit Architectural Trade-Offs

| Decision | Benefit | Trade-Off / Limitation |
| --- | --- | --- |
| **Separate FastAPI & MCP services** | Clean protocol boundary, standard external MCP compatibility (Inspector, judges), zero direct DB writes from LLM. | Adds one extra network hop per tool call and a second Render Free service that can cold-start independently. |
| **Stateless Streamable HTTP (`stateless_http=True`)** | Eliminates sticky-session hijacking, scales horizontally, survives container restarts cleanly. | Every MCP request re-validates the JWT and opens a short-lived DB session (~extra DB check latency). |
| **Render Free + Neon Free + Google AI Studio free tier** | **`$0.00/mo` hosting** and `$0.00` free-tier inference budget for competition evaluation. | Render Free spins down after 15 min idle (~30–60 s cold start); Google AI Studio enforces strict RPM/TPM/RPD quotas (`480 RPD`). |
| **In-memory `GeminiRateLimiter`** | Zero Redis dependency or extra cost; concurrency-safe PT DST reset & token reservation. | Counters reset if the API container restarts or scales beyond 1 worker (`--workers 1`). |
| **Restart-safe timestamp-derived order simulator** | Survives crashes and deployments without Celery/background workers or leaked timers. | Transitions synchronize on read/poll (`GET /orders/{id}`, `track_order`, SSE poll) rather than real courier webhooks. |
| **Deterministic regex/state-machine consent guard** | Zero-LLM-cost, immune to prompt injection, strict action binding & stale-pending dismissal (`CONSENT_ACTION_MISMATCH`). | Unusual multi-clause or misspelled confirmation replies fall back conservatively to `AMBIGUOUS_CONSENT` (safe: zero mutations). |
| **Eval-side `EvaluationCallBudget` vs. black-box HTTP** | Strictly caps local/direct/retry calls and halts before exceeding caps on subsequent intents. | Cannot interrupt internal Gemini tool-loop steps mid-request on a remote black-box HTTP endpoint without server-side budgeting. |
| **Browser Web Speech API (STT/TTS)** | Zero paid audio APIs; zero raw audio recorded, stored, or uploaded by Twiggy Genie. | Best support in Chrome/Edge; Firefox/Safari fall back to text input; browser speech recognition may use the browser provider's service. |
| **Sanitized public Git branch (excluding `data/`)** | Preserves restricted competition dataset compliance and keeps zero secrets in GitHub history. | Requires authorized users to supply `data/` locally to re-seed from scratch or run full dataset-dependent scripts. |

---

## 8. Official IndiaAI Open Compliance Matrix

| ID | Official Requirement | Status |
| --- | --- | --- |
| **M1** | Auth and profile | `COMPLETE` (`POST /api/v1/auth/register`, `login`, `GET /auth/me`, `GET/PUT /profile`, Argon2id, JWT, `POST /api/eval/token`, eval immutability) |
| **M2** | Commerce API and order lifecycle simulator | `COMPLETE` (catalog, cart CRUD, Decimal `₹0`-extra-fee pricing, single-restaurant rule, preview/place/cancel/track, restart-safe lifecycle) |
| **M3** | Remote Streamable HTTP MCP server | `COMPLETE` (Official Python MCP SDK, stateless `/mcp`, per-request JWT auth, 8 mandatory + 5 helper typed tools, MCP Inspector v2.20.0 verified) |
| **M4** | Genie natural-language agent | `COMPLETE` (`google-genai`, `gemini-3.5-flash-lite`, dynamic MCP tool binding, ML-1 Hinglish/Devanagari grounding, Day 6 action-bound consent) |
| **M5** | Code-level guardrails | `COMPLETE` (backend/DB hard-blocks, untrusted framing, `clear_cart` guardrail, action-bound consent + stale dismissal, `>₹2k` 2-stage approval, redaction) |
| **M6** | End-to-end evaluations | `COMPLETE` (Historical `2c26577` resumed 2-session benchmark: **`40/40`** + **`22/22`** safety probes incl. natural `310.50 s` expiry; sanitized report in [evals/reports/day5_resumed_2c26577/summary.md](evals/reports/day5_resumed_2c26577/summary.md); Day 6 `72ee2fe` adds automated violation/MCP/cost reporting) |
| **G1** | Streaming replies and readable tool-call trace | `COMPLETE` (Authenticated Fetch SSE + collapsible `Activity` trace) |
| **G2** | Preference memory | `COMPLETE` (Past-order preference memory derived from non-cancelled `orders` with enable/disable/clear controls at `/profile`) |
| **G3** | Live order tracking pushed into chat | `COMPLETE` (Authenticated SSE `GET /api/v1/orders/{id}/stream` + React tracking page & Genie chat live updates, zero Gemini calls) |
| **Bonus** | Voice STT/TTS, Hinglish, Group Ordering, Time/Weather | `COMPLETE` (Manual Chrome/Edge voice/TTS **`8/8 PASS`**, Hinglish `ML-1` **`7/7 PASS`**, group carts & Open-Meteo/`wttr.in` weather) |
