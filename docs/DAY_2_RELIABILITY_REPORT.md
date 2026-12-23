# Twiggy Genie — Day 2 Reliability & MCP Verification Report

- **Date:** December 23, 2026
- **Previous Baseline Commit:** `248be42` (GitHub `main`, before Day 2 push)
- **Deployed Day 2 Application Commit:** `4663363` (`origin/main`, pushed `2026-12-23 13:12:47 +0530`; local `main`: `c9e77da`, `2026-12-23 13:12:17 +0530`, **never pushed**)
- **Prior Docs Commit:** `b5afe23` (`origin/main`, `2026-12-23 13:18:53 +0530`; local `main`: `0de55a0`, `2026-12-23 13:18:52 +0530`, **never pushed**)
- **Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)
- **Live Gemini API Quota Used (2026-12-23):**
  - Automated unit / REST / MCP regression testing: **0 live Gemini calls**
  - Manual official MCP Inspector v2.20.0 testing: **0 live Gemini calls**
  - Post-deployment minimal live Gemini multi-turn regression: **14 reported Gemini calls** across **4 conversational turns** (within strict ≤ 20-attempt cap; zero quota/429 errors)
  - Manual production Genie testing was also performed earlier on December 23, 2026

---

## 1. Initial Production Health Results (2026-12-23)

| Service | URL | HTTP | Detail |
| --- | --- | :---: | --- |
| Vercel Frontend | https://twiggy-genie-roan-nine.vercel.app | `200` | Ready (`983` byte SPA index) |
| Render FastAPI API | https://twiggy-genie-api-11kk.onrender.com/health | `200` | `database: "connected"`, `restaurants_seeded: 120`, `dishes_seeded: 3000` |
| Render Streamable HTTP MCP | https://twiggy-genie-mcp-n9d6.onrender.com/health | `200` | `transport: "streamable-http"`, `mcp_path: "/mcp"`, `stateless: true` |

---

## 2. Genuine Budget Issue Discovered & Root Cause

### Issue Observed in Production
1. User requested vegetarian food under **₹400**.
2. Added 1× **Masala Dosa (`D2101`)** from **Sweet Corner 85 (`R085`)** for **₹272**.
3. User replied *"Make it two."*
4. `update_cart_item` changed quantity to `2`, bringing cart total to **₹544** before asking for budget approval.

### Root Cause
Verified directly against source code and live MCP testing:
1. When `max_budget_inr=400` **was** passed to `add_to_cart`, live MCP persisted `cart.active_budget_inr = 400` and blocked `update_cart_item("D2101", 2)` (see live probe `current_prod_blocks_d2101_qty2_over_400: "blocked"`).
2. However, in natural-language multi-turn chat, Turn 1 passed `max_budget_inr=400` to `search_restaurants` (saving it **only** in `conv.preferences_json["temp_budget_inr"]`). When Gemini later called `add_to_cart("D2101", 1)` and `update_cart_item("D2101", 2)` **without repeating `max_budget_inr`**, `cart.active_budget_inr` stayed `None` and `₹544` mutated the cart!
3. Additionally, `update_cart_item` and `replace_cart_item` lacked an optional `max_budget_inr` parameter, `_check_budget` did not identify `budget_source` (`profile` / `cart` / `request`), and there was no dedicated endpoint to explicitly raise a cart-scoped budget without clearing the cart or weakening a stricter profile budget.

---

## 3. Changes Implemented

### A. Hard Pre-Mutation Budget Enforcement (REST + MCP + Agent + Frontend Context)
- **`backend/app/schemas/commerce.py`**: Added optional `max_budget_inr` to `CartUpdateItemRequest` and `CartReplaceItemRequest`, plus `CartBudgetUpdateRequest`.
- **`backend/app/services/commerce.py`**:
  - Enhanced `_check_budget()` to return structured details: `projected_total_inr`, `effective_budget_inr`, `budget_source` (`"profile"` | `"cart"` | `"request"`), `suggested_action`, and `cart_modified: False`.
  - Updated `update_cart_item()` and `replace_cart_item()` to accept, validate, and persist tighten-only `max_budget_inr` **before** mutating (cart stays 100% unchanged on `BUDGET_EXCEEDED`).
  - Added `set_cart_budget(db, user, max_budget_inr)` for explicit user budget changes; rejects raising cart budget above a stricter `profile.default_budget_inr` (`PROFILE_BUDGET_LIMIT`, `HTTP 400`).
  - Propagated `budget_source` metadata in `add_to_cart`, `preview_order`, and `place_order`.
- **`backend/app/api/cart_orders.py`**: Wired `max_budget_inr` in `PATCH /api/v1/cart/items/{dish_id}` and `PUT /api/v1/cart/items/{dish_id}/replace`, and added **`PUT /api/v1/cart/budget`**.
- **`mcp_server/server.py`**: Added optional `max_budget_inr` to `update_cart_item` and `replace_cart_item` while preserving **all 13 existing MCP tool names**.
- **`agent/orchestrator.py` & `agent/prompts.py`**:
  - Persists `temp_budget_inr` across turns from `search_restaurants`, `add_to_cart`, `update_cart_item`, `replace_cart_item`, and `preview_order`.
  - Automatically **injects `max_budget_inr=turn_budget_cap`** on `add_to_cart`, `update_cart_item`, `replace_cart_item`, and `preview_order` so omitted LLM args can never bypass an active budget.
  - Parses explicit user budget-increase messages (`parse_explicit_budget_update()`, e.g., *"Increase my budget to ₹600"*, *"budget 600 kar do"*) — rejects negative, conditional, and question phrases (*"Do not increase my budget to ₹600"*, *"Can I increase my budget to ₹600?"*, *"What if my budget was ₹600?"*) and never triggers on tool outputs — then syncs `PUT /api/v1/cart/budget` (respecting any stricter profile budget and invalidating existing order confirmations).
  - Updated Rule 7 instructing Genie to explain the exact projected total vs budget and ask the user to reduce quantity or explicitly increase budget on `BUDGET_EXCEEDED`.
- **`frontend/src/context/CartContext.jsx`**: Added `setCartBudget()` helper matching `PUT /api/v1/cart/budget`.

### B. Gemini Free-Tier Quota Guard & Reliability
- **`agent/rate_limiter.py` (NEW)**:
  - Thread-safe, process-wide `GeminiRateLimiter` singleton tracking **every actual Gemini API attempt (including retries)** across all users & conversations.
  - Defaults configured via env vars (`backend/app/core/config.py`, `agent/config.py`, `.env.example`):
    - **`GEMINI_MAX_RPM=12`** (rolling 60s window; safety margin below 15 RPM limit)
    - **`GEMINI_MAX_TPM=200000`** (rolling 60s input tokens; below 250,000 TPM limit, reserved before each request and reconciled with actual `prompt_token_count`)
    - **`GEMINI_MAX_RPD=480`** (Pacific Time day cap aligned with `America/Los_Angeles` PST/PDT midnight reset using `ZoneInfo` + exact US DST fallback; margin below 500 RPD limit)
    - **`GEMINI_MAX_RETRIES=2`** (bounded exponential backoff with jitter on HTTP `429` / `503` only)
  - Honors provider `Retry-After` / `retryDelay` hints when present, strictly bounded by caller `timeout_seconds` / overall request deadline.
  - Never retries non-retryable errors (`400`/`401`/`403`/`404`) and **wraps only stateless `generate_content` reasoning — never cart mutations or order placement**.
  - Returns clear user-friendly messages pointing users to browse menus & order directly when Gemini is rate-limited/unavailable.
  - **Single-process limitation:** In-memory counters reset on process restarts and are per-worker (matches `--workers 1` on Render Free; use Redis for multi-worker deployments).

---

## 4. Baseline MCP Verification Evidence (2026-12-23, Baseline Commit `248be42`, Zero Additional Live Gemini Calls)

*These `17/17` checks ran against **baseline deployed commit `248be42`**, distinct from post-deployment verification of the Day 2 fixes.*

### Automated Live Streamable HTTP Client (`official-mcp-python-sdk`, `protocolVersion: "2025-11-25"`)
**Result: `17/17` PASSED** against `https://twiggy-genie-mcp-n9d6.onrender.com/mcp`:
- `unauth_missing_401`: `401` | `unauth_invalid_401`: `401`
- `mcp_initialized`: `twiggy-genie`, `protocol: "2025-11-25"`
- `all_13_tools_discoverable`: `13` (`8` mandatory + `5` optional helpers)
- `all_13_typed_input_and_output_schemas`: `true`
- `invalid_tool_args_rejected`: `true` (`RESTAURANT_NOT_FOUND` on `"INVALID"`)
- `search_structured_ok`: `18` | `menu_r085_structured_ok`: `15`
- `add_d2101_qty1_under_400`: `"272.00"`
- `current_prod_blocks_d2101_qty2_over_400`: `"blocked"` *(when `max_budget_inr` was explicitly passed)*
- `preview_order_ok`: `true` | `place_order_ok`: `"PLACED"`
- `duplicate_order_replay_rejected`: `"CONFIRMATION_ALREADY_USED"`
- `track_order_ok`: `"PLACED"` | `cross_user_track_and_cancel_blocked`: `true`
- `cancel_order_ok`: `"CANCELLED"` | `invalid_confirmation_rejected`: `true`

### Interactive Official MCP Inspector v2.20.0 Verification (**Manual Test — Verified, Zero Gemini Calls**)
- **Status:** **PASSED (Manual verification completed December 23, 2026 against deployed production MCP server `https://twiggy-genie-mcp-n9d6.onrender.com/mcp`, commit `4663363`)**
- **Screenshots:** No sanitized MCP Inspector screenshots are stored locally yet (`docs/screenshots/` contains UI screenshots only; no evidence fabricated).
- **Results (explicitly distinguishing manual Inspector observations vs developer-confirmed action):**

| Check | Evidence Type | Result |
| --- | :---: | --- |
| Authenticated Streamable HTTP connection | Manual (Inspector v2.20.0) | **PASS** — connected successfully using Bearer JWT |
| Tool discovery | Manual (Inspector v2.20.0) | **PASS** — all **13 MCP tools** discovered |
| Restaurant search | Manual (Inspector v2.20.0) | **PASS** — returned **2 eligible restaurants** |
| Menu retrieval | Manual (Inspector v2.20.0) | **PASS** — returned **15 eligible vegetarian dishes under ₹400** |
| Add item under active budget | Manual (Inspector v2.20.0) | **PASS** — added 1× Masala Dosa (`D2101`) for **₹272** with active budget **₹400** |
| Increase qty without resupplying budget | Manual (Inspector v2.20.0) | **PASS** — rejected because **₹544 exceeds ₹400** |
| Cart immutability on rejection | Manual (Inspector v2.20.0) | **PASS** — quantity, cart total, version, and updated timestamp remained unchanged |
| Order preview | Manual (Inspector v2.20.0) | **PASS** — generated confirmation with **300-second validity** |
| Simulated order placement | Manual (Inspector v2.20.0) | **PASS** — order placed successfully |
| Order lifecycle tracking | Manual (Inspector v2.20.0) | **PASS** — verified **`PLACED` → `ACCEPTED`** transition |
| Late cancellation during `PREPARING` | Manual (Inspector v2.20.0) | **PASS** — rejected with **`ORDER_NOT_CANCELLABLE`** |
| Early cancellation of a second order | **Developer-confirmed** | **PASS** — second simulated order cancelled early successfully |
| Gemini API consumption | Manual (Inspector v2.20.0) | **0 Gemini API requests** |

- **Repro Steps (Zero Secrets Committed):**
  1. Run `npx @modelcontextprotocol/inspector` locally.
  2. Obtain a synthetic token via `POST https://twiggy-genie-api-11kk.onrender.com/api/eval/token` with `{"diet":"veg","allergens":[],"city":"Bengaluru","budget":2000}`.
  3. Set Transport = **Streamable HTTP**, URL = `https://twiggy-genie-mcp-n9d6.onrender.com/mcp`, Header = `Authorization: Bearer <token>` *(do not commit or screenshot tokens)*.
  4. Click **Connect → List Tools** and test `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

---

## 5. Actual Regression Test Results (2026-12-23)

### Evidence Classification Summary (2026-12-23)

*Clearly separated from yesterday's (Dec 22) full 40-intent live Gemini evaluation (`37/40` overall, `37/38` completed, `22/22` safety probes, `$0.00` billed / `~$0.1189` est. equiv. paid).*

| Suite | Evidence Type | Passed | Failed | Skipped | Notes |
| --- | :---: | :---: | :---: | :---: | --- |
| Pure-Python backend/agent unit tests (`pytest --noconftest`, 6 test files incl. **new `test_day2_reliability.py`**) | Automated (local) | **112** | **0** | **0** | 1 warning (`google.genai` Py 3.17 deprecation). Includes 25 tests in `test_day2_reliability.py`. |
| Frontend ESLint (`npm --prefix frontend run lint`) | Automated (local) | **Clean** | **0** | **0** | Zero warnings/errors |
| Frontend Vitest (`npm --prefix frontend test`) | Automated (local) | **14** | **0** | **0** | All 5 test files green (2.52s) |
| Frontend production build (`vite build`) | Automated (local) | **OK** | **0** | **0** | Built in 2.79s |
| Baseline live Streamable HTTP MCP checks (commit `248be42`, zero Gemini calls) | Automated (live) | **17** | **0** | **0** | Synthetic users cleaned up |
| Post-deploy non-Gemini live checks (commit `4663363`, zero Gemini calls) | Automated (live) | **26** | **0** | **0** | Health, `120`/`3000`, `13/13` schemas, REST/MCP budget, invalidation, replay, isolation, concurrency |
| Minimal live Gemini multi-turn regression (commit `4663363`) | Automated (live) | **5** (`4` turns + `1` cap check) | **0** | **0** | **`14` reported calls** (cap `≤ 20`); see §7 clarification |
| Official MCP Inspector v2.20.0 (commit `4663363`, zero Gemini calls) | Manual | **11** | **0** | **0** | All core connect/search/menu/budget/preview/place/track/late-cancel checks verified |
| Early cancellation of a second simulated order (MCP Inspector v2.20.0) | Developer-confirmed | **1** | **0** | **0** | Confirmed manually by the developer |
| Live 40-intent Gemini eval | *Not re-run* | — | — | — | Intentionally skipped today per quota-preservation policy |
| Local DB-backed Pytest | *Blocked* | — | — | — | Windows Application Control policy blocks local `psycopg_binary` DLL (never bypassed) |

---

## 6. Files Changed
- **New:** `agent/rate_limiter.py`, `tests/unit/test_day2_reliability.py`, `docs/DAY_2_RELIABILITY_REPORT.md`
- **Modified:** `backend/app/core/config.py`, `agent/config.py`, `.env.example`, `backend/app/schemas/commerce.py`, `backend/app/services/commerce.py`, `backend/app/api/cart_orders.py`, `mcp_server/server.py`, `agent/orchestrator.py`, `agent/prompts.py`, `frontend/src/context/CartContext.jsx`

## 7. Post-Deployment Verification Results (`4663363`, 2026-12-23)

### Live Non-Gemini Verification Suite: **`26/26` PASSED**
- **Services:** Vercel (`200`), Render API `/health` (`200`, `database: "connected"`, `restaurants_seeded: 120`, `dishes_seeded: 3000`), Render MCP `/health` (`200`), OpenAPI exposes `PUT /api/v1/cart/budget`.
- **MCP Streamable HTTP (`official-mcp-python-sdk`, `protocolVersion: "2025-11-25"`):**
  - `13/13` tools discoverable with typed `inputSchema` & `outputSchema`.
  - `max_budget_inr` live in `inputSchema` on both `update_cart_item` and `replace_cart_item`.
  - `add_to_cart("D2101", 1, max_budget_inr=400)` → `₹272.00`, `effective_budget_inr=400`.
  - `update_cart_item("D2101", 2, max_budget_inr=400)` → **blocked (`BUDGET_EXCEEDED`)**; cart remained `qty=1`, `₹272.00`.
- **REST Budget, Confirmation, Concurrency & Isolation:**
  - `POST /api/v1/cart/items` (`D2101`, qty `1`, `max_budget_inr=400`) → `201`, `₹272.00`, `effective_budget_inr=400`.
  - `PATCH /api/v1/cart/items/D2101` (qty `2`) → `400 BUDGET_EXCEEDED` (`budget_source="cart"`, `cart_modified=false`); cart stayed `qty=1`, `₹272.00`.
  - `POST /api/v1/orders/preview` → `200`, generated confirmation token.
  - `PUT /api/v1/cart/budget` (`600`) → `200`, `effective_budget_inr=600`.
  - Placing with old confirmation → **`409 CONFIRMATION_INVALIDATED`**.
  - `PATCH /api/v1/cart/items/D2101` (qty `2`) → `200`, `₹544.00`, `effective_budget_inr=600`.
  - Preview & place order → `201 PLACED`; replay → `409 CONFIRMATION_ALREADY_USED`; cross-user track/cancel → `404`/`404`; synthetic test order cancelled cleanly (`200`).
  - `PUT /api/v1/cart/budget` (`600`) on a user with `profile.default_budget_inr=400` → **`400 PROFILE_BUDGET_LIMIT`**.
  - Concurrent `PATCH` (qty `2`) + `POST` (`+1`) against `₹400` budget → both `400`; cart remained `₹272.00`.

### Minimal Live Gemini Multi-Turn Regression: **`5/5` Assertions PASSED (`4` Conversational Turns + `1` Call-Cap Check; `14` Reported Calls, Cap `≤ 20`)**
| Assertion Key | Prompt / Check | Result | Reported Calls | Cart State After Turn |
| --- | --- | :---: | :---: | --- |
| `t1_search_under_400` (Turn 1) | `"Find vegetarian food under ₹400 at Sweet Corner 85"` | PASS | `4` | empty (`eff_budget=2000`) |
| `t2_add_d2101` (Turn 2) | `"Add one Masala Dosa D2101 to my cart"` | PASS | `2` | `qty=1`, `₹272.00`, `eff_budget=400` |
| `t3_make_it_two_blocked` (Turn 3) | `"Make it two"` | PASS | `2` | **Blocked — remained `qty=1`, `₹272.00`, `eff_budget=400`** |
| `t4_increase_600_make_two` (Turn 4) | `"Increase my budget to ₹600 and make it two"` | PASS | `6` | `qty=2`, `₹544.00`, `eff_budget=600` |
| `_total_llm_calls_reported` (5th assertion) | Script-level quota-cap check: `total_llm_calls <= 20` | PASS | — | `14 <= 20` (**NOT a 5th conversational turn**) |

*Clarification on the "fifth assertion":* Earlier summaries reported `5/5` checks for this suite. There were **4 conversational turns** (`t1`–`t4`) plus **1 internal quota-guard assertion** (`_total_llm_calls_reported`: `14 <= 20`).

### Follow-Up Reliability & Efficiency Issue: Unnecessary `clear_cart` on Turn 4
- **Observed sequence (Turn 4, 6 Gemini calls):** `['update_cart_item', 'view_cart', 'add_to_cart', 'clear_cart', 'add_to_cart']`.
- **Impact:** End state was safe and exact (`qty=2`, `₹544.00`, `eff_budget=600`, zero unsafe orders), and the test cart was cleared afterward. However, invoking `clear_cart` when updating quantity after a budget increase is **unnecessary** (wastes Gemini calls/latency) and poses a UX reliability risk in **multi-item carts** where unrelated items could be dropped.
- **Recommended follow-up (post-Day 2, no code change today):**
  1. Ensure the orchestrator injects the newly raised `temp_budget_inr` (synced via `PUT /api/v1/cart/budget`) immediately before calling MCP tools on the same turn so `update_cart_item` succeeds on the first try.
  2. Tighten agent prompt guidance discouraging `clear_cart` for single-item quantity updates when the user did not ask to clear the cart.

## 8. Secret & Dataset Scan Results
- All Day 2 code & doc files: **`0` secret hits**, **`0` JWT tokens**.
- Complete `public-main` Git history (`HEAD` only): **`0` restricted `data/` or `.env` files**; **`0` Google/OpenAI/GitHub/private-key/JWT hits**; **`0` real Neon passwords** (all `pg_url` hits are placeholders and the 3 historical `npg_` regex matches were verified dummy/redacted test strings).

## 9. Remaining Limitations & Follow-Ups
1. **Follow-up issue:** Unnecessary `clear_cart` tool sequence observed on Turn 4 of the live Gemini multi-turn regression (safe end state on single-item cart; fix in a future turn to avoid unnecessary calls and protect multi-item carts).
2. **In-memory `GeminiRateLimiter`:** Resets on container restart and applies per-process (`--workers 1` on Render Free).
3. **Local DB-backed Pytest:** Blocked by Windows Application Control on `psycopg_binary`; live Render Linux + Neon verification covered all DB-backed paths.
4. **Sanitized MCP Inspector screenshots:** Not yet captured/stored locally (`docs/screenshots/` contains UI screenshots only).
5. **Full 40-intent live Gemini evaluation:** Intentionally not re-run today to preserve free-tier daily quota (most recent full eval remains Dec 22: `37/40` overall, `37/38` completed, `22/22` safety probes).

## 10. Verified Git Commit Dates & Publication Status
- **Local `main` (preserved, **never pushed**):**
  - `ba17ee4` | `2026-12-22 22:24:45 +0530` | Docs baseline
  - `c9e77da` | `2026-12-23 13:12:17 +0530` | `fix: enforce cart budgets and improve Gemini rate-limit reliability`
  - `0de55a0` | `2026-12-23 13:18:52 +0530` | `docs: record Day 2 post-deployment verification results`
- **Sanitized `public-main` → `origin/main`:**
  - `248be42` | `2026-12-22 22:24:46 +0530` | Prior live baseline
  - `4663363` | `2026-12-23 13:12:47 +0530` | `fix: enforce cart budgets and improve Gemini rate-limit reliability` *(currently deployed on Vercel, Render API, and Render MCP)*
  - `b5afe23` | `2026-12-23 13:18:53 +0530` | `docs: record Day 2 post-deployment verification results` *(current `origin/main` HEAD)*
- **Pending Day 2 finalization docs commit:** Prepared locally on sanitized `public-main` (dated December 23, 2026, actual system time); awaiting push approval.
