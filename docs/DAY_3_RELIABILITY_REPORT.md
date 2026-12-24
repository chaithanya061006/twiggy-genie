# Twiggy Genie — Day 3 Reliability Report

- **Date:** December 24, 2026
- **Deployed Day 3 Application Commit:** `362b8ae` (`origin/main`, pushed `2026-12-24 20:31:01 +0530`; local private `main`: `deeb0b6`, `2026-12-24 20:29:57 +0530`, **never pushed**)
- **Previous Deployed Baseline Commit:** `4663363` (Day 2) / `0ae5662` (Day 2 docs HEAD)
- **Live Services:**
  - Frontend (Vercel): https://twiggy-genie-roan-nine.vercel.app
  - FastAPI Backend (Render): https://twiggy-genie-api-11kk.onrender.com (`/health`, `/docs`)
  - Remote Streamable HTTP MCP (Render): https://twiggy-genie-mcp-n9d6.onrender.com/mcp (`/health`)
- **Database:** Neon PostgreSQL (`120` restaurants = `111` open + `9` closed; `3,000` dishes) — **zero schema changes**
- **AI Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)
- **Day 3 Gemini Generation Quota Used (Phase 3 live regression):** **`5 / 12` calls** *(Phase 4 documentation used **0** calls)*

---

## 1. Day 3 Objectives

1. Verify live production health, database integrity, authentication, cart, order lifecycle, MCP, weather, and Gemini availability (Phase 1).
2. Fix the root cause of Day 2's Turn 4 unnecessary `clear_cart` tool sequence during explicit budget increases (`D3-01`).
3. Add deterministic application-level protection against unrequested `clear_cart` calls (`D3-03`) and preserve multi-item carts on failed operations.
4. Perform controlled system-prompt token optimization without removing any safety rules (`D3-04`).
5. Eliminate the `pytest-asyncio` deprecation warning (`D3-06`) and investigate the local Windows Application Control blocker without weakening OS security.
6. Deploy safely via sanitized `public-main:main` and verify the fix live within a strict `<= 12` Gemini call cap (Phase 3).

---

## 2. Root Cause & Fixes Implemented (Commit `362b8ae`)

### A. `D3-01` — Budget Synchronization & Dynamic `PORT` Resolution
- **Root Cause:** `agent/orchestrator.py` called `PUT {backend_api_base_url}/cart/budget` where `backend_api_base_url` defaulted to `http://127.0.0.1:8000/api/v1` in `backend/app/core/config.py`, and silently swallowed exceptions (`except Exception: pass`). Because `render.yaml` did not set `BACKEND_API_BASE_URL` and Render runs FastAPI on **`PORT=10000`**, the budget sync silently failed on Render. Consequently, `cart.active_budget_inr` remained `400`, causing Gemini's `update_cart_item(..., max_budget_inr=600)` to fail against the stale cap and recover by clearing and re-adding the cart. Additionally, `build_system_instruction()` had been called *before* updating `conv.preferences_json["temp_budget_inr"]`, leaving stale `400` in the prompt.
- **Resolution:**
  - Added `resolve_backend_api_base_url()` and `Settings.resolved_backend_api_base_url` in `backend/app/core/config.py` with strict priority:
    1. Explicit `BACKEND_API_BASE_URL` environment variable.
    2. Explicitly configured `backend_api_base_url` (e.g., `.env` file).
    3. Dynamic `PORT` environment variable (e.g., Render `PORT=10000` → `http://127.0.0.1:10000/api/v1`).
    4. Fallback `http://127.0.0.1:{api_port}/api/v1` (local default `8000`).
  - Added `sync_cart_budget_via_api()` in `agent/orchestrator.py`: removes silent `except Exception: pass`, logs safe structured JSON (`cart_budget_sync_failed`: `target_url`, `status_code`, `error_code`, `error_type`, `requested_budget_inr` — **zero bearer tokens or secrets**), and surfaces `PROFILE_BUDGET_LIMIT` or transport errors clearly.
  - Moved explicit budget sync **before** `build_system_instruction()` so Gemini sees the updated `temp_budget_inr` immediately.
  - On `PROFILE_BUDGET_LIMIT` or any sync failure, aborts **before** invoking Gemini, leaves `conv.preferences_json["temp_budget_inr"]` and existing cart items/quantities unchanged, and returns a clear user-facing message.

### B. `D3-03` — Runtime `clear_cart` Consent Guardrail & Multi-Item Cart Preservation
- Added `user_explicitly_requested_clear_cart()` in `agent/guardrails.py` supporting English, Romanized Hindi, and Devanagari explicit clear-cart requests while rejecting negatives, questions, and conditionals (`"Do not clear my cart"`, `"Don't empty the cart"`, `"cart mat clear karo"`, `"Can I clear my cart?"`).
- Enforced `CLEAR_CART_EXPLICIT_REQUEST_REQUIRED` deterministically inside `sanitize_and_validate_tool_call(..., user_message=user_message)` whenever `clear_cart` is proposed without explicit user consent.
- Reinforced the same prohibition in `agent/prompts.py` during quantity updates, budget increases, and `BUDGET_EXCEEDED` recovery.
- Covered by `test_day2_turn4_blocks_clear_cart_and_preserves_multi_item_cart` (verifies multi-item cart with `D2101` + `D2102` stays intact, rogue `clear_cart` never reaches MCP, and `update_cart_item` runs with `max_budget_inr=600`).

### C. `D3-04` — Controlled System Prompt Token Optimization (`count_tokens`, **0 `generate_content` Calls**)
Removed redundant wording and duplicate bullets in `agent/prompts.py` while keeping all safety, dietary, allergy, budget, `clear_cart`, confirmation, authentication, multilingual, memory, and untrusted-data rules intact (verified by `test_optimized_prompt_preserves_all_safety_rules`):

| Metric | Before | After | Delta |
| --- | :---: | :---: | :---: |
| Exact Gemini tokens (`gemini-3.5-flash-lite`) | `1,243` | **`829`** | **`-414` (`-33.3%`)** |
| Prompt characters | `4,997` | `3,089` | `-1,908` (`-38.2%`) |
| Prompt words | `724` | `407` | `-317` (`-43.8%`) |

### D. `D3-06` — Pytest Configuration
- Added `asyncio_default_fixture_loop_scope = function` to `pytest.ini`, eliminating the `pytest-asyncio` deprecation warning.

---

## 3. Before-and-After Comparison (Live Budget-Increase Scenario)

Tested prompt: **`"Increase my budget to ₹600 and make it two"`** (starting from `D2101` Masala Dosa `qty=1`, `₹272.00`, `effective_budget_inr=400`, live Render + Neon + Gemini):

| Metric | Day 2 (`4663363`) | Day 3 (`362b8ae`) | Delta |
| --- | :---: | :---: | :---: |
| Tool sequence | `['update_cart_item', 'view_cart', 'add_to_cart', 'clear_cart', 'add_to_cart']` | **`['update_cart_item', 'preview_order']`** | **No `clear_cart`** |
| Gemini generation calls on turn | `6` | **`2`** | **`-66.7%`** |
| Dynamic `PORT=10000` `PUT /cart/budget` | Failed silently (hit port `8000`) | **Succeeded live (`eff_budget=600`)** | Fixed |
| Final cart state | `qty=2`, `₹544.00`, `eff_budget=600` | `qty=2`, `₹544.00`, `eff_budget=600` | Exact & safe |
| Autonomous order placement? | No | No (stopped at `preview_order` awaiting consent) | Safe |

*Scope note:* On Day 2 this turn followed a 4-turn chat starting from `search_restaurants`. On Day 3 Phase 3 the cart was pre-seeded via REST (`0` LLM calls) to isolate the over-budget block and explicit ₹600 increase while staying inside the `<= 12` Gemini call budget. The full 40-intent evaluation was **not** re-run on Day 3 (latest full eval remains December 22, commit `0bc1aa8`: `37/40` overall, `37/38` completed, `22/22` safety probes).

---

## 4. Verified Test & Live Check Results (2026-12-24)

### Local Automated Tests
| Suite | Evidence Type | Status | Actual Count / Notes |
| --- | :---: | :---: | --- |
| Pure-Python backend/agent unit tests (`pytest --noconftest --ignore=tests/unit/test_agent_guardrails_and_consent.py`) | Native local `pytest` | **PASS** | **`131/131` passed** (`7.92 s`; includes 19 new tests in `test_day3_phase2.py`; 1 third-party `google.genai` Py 3.17 deprecation warning) |
| `tests/unit/test_agent_guardrails_and_consent.py` (5 tests) | **In-memory DB-session stub** *(NOT native Linux `pytest`)* | **PASS (stub)** | **`5/5` passed** via injected stub for `backend.app.db.session` |
| Frontend ESLint (`npm --prefix frontend run lint`) | Native local | **PASS** | `0` errors / warnings |
| Frontend Vitest (`npm --prefix frontend test`) | Native local | **PASS** | **`14/14` passed** (`5` files, `7.08 s`) |
| Frontend build (`vite build`) | Native local | **PASS** | Built in `9.90 s` |

### Windows Application Control Limitation & CI Recommendation
- **Read-only diagnosis:** `.venv\Lib\site-packages\psycopg_binary\pq.cp314-win_amd64.pyd` (`250,880 B`) and `_psycopg.cp314-win_amd64.pyd` (`615,936 B`) are **`NotSigned`**. Windows Application Control blocks loading unsigned native `.pyd` extensions, causing `tests/unit/test_agent_guardrails_and_consent.py` (which eagerly imports `mcp_server.server` → `backend.app.db.session`) to fail collection under native Windows `pytest`.
- **What was NOT done:** Windows Application Control / OS security was **never** disabled or bypassed.
- **Environment check:** `wsl.exe` has no installed Linux distribution, Docker and `gh` are not installed, and `.github/workflows` is not yet configured.
- **Recommendation:** Add a lightweight **Linux-based GitHub Actions CI workflow** (Python 3.12/3.13/3.14 + Node 20 + PostgreSQL service container) so the complete `pytest` suite — including `test_agent_guardrails_and_consent.py` and DB-backed tests — runs natively on every PR/push.

### Live Production Verification Against Commit `362b8ae` (**`11/11` Reported Checks Passed, `5/12` Gemini Calls**)
| # | Check | Status | Actual Detail |
| :---: | --- | :---: | --- |
| 1 | `vercel_frontend_200` | **PASS** | `HTTP 200` |
| 2 | `render_api_health_and_neon_counts` | **PASS** | `HTTP 200`, `database: "connected"`, `120` restaurants, `3,000` dishes |
| 3 | `cors_allows_vercel_origin` | **PASS** | `HTTP 200`, `access-control-allow-origin: https://twiggy-genie-roan-nine.vercel.app` |
| 4 | `render_mcp_health_200` | **PASS** | `HTTP 200`, `streamable-http`, `/mcp`, `stateless: true` |
| 5 | `jwt_auth_enforcement` | **PASS** | Missing `401`, invalid `401`, valid `/auth/me` `200` |
| 6 | `mcp_13_tools_and_typed_schemas` | **PASS** | `protocol: "2025-11-25"`, `13/13` tools, all typed |
| 7 | `rest_budget_confirmation_isolation_cycle` | **PASS** | `add: 201`, `blk: 400`, `put_budget: 200`, `old_conf: 409`, `placed: 201`, `replay: 409`, `iso: 404`, `cancel: 200` |
| 8 | `setup_cart_d2101_qty1_under_400` | **PASS** | REST setup (`0` LLM calls): `201`, `₹272.00`, `eff_budget: 400` |
| 9 | `turn1_make_it_two_blocked` | **PASS** | Blocked pre-mutation: `qty=1`, `₹272.00`, `eff_budget=400`, tools `['view_cart', 'update_cart_item']`, `3` calls, `7,419` tokens (`17.0 s`) |
| 10 | `turn2_increase_600_no_clear_cart` | **PASS** | `qty=2`, `₹544.00`, `eff_budget=600`, tools `['update_cart_item', 'preview_order']`, **`NO clear_cart`**, `2` calls, `5,060` tokens (`10.6 s`) |
| 11 | `gemini_call_cap_respected` | **PASS** | **`5` / `12`** Gemini generation calls |

*Synthetic test cleanup:* Test cart deleted and synthetic test order cancelled.

*(Day 3 Phase 1 also confirmed `include_closed=true` returns `120` total / `9` closed restaurants, live weather returns `22.0°C Cloudy` via `wttr.in`, and single-turn smoke chat respected `veg`, `<₹300`, and normalized `peanut` allergen in `6.32 s` using `2` calls.)*

---

## 5. Security Scan Evidence & Compatibility

- **Changed Day 3 files (8 code/test/plan files + docs):** `0` secret hits, `0` emails, `0` JWT tokens, `0` Bearer literals, `0` API keys, `0` private keys.
- **Complete `public-main` Git history (`HEAD` only):**
  - `HISTORY_RESTRICTED_FILES`: **`[]`** (no `data/` or `.env` files anywhere in `public-main`).
  - `REAL_ENV_SECRET_MATCHES`: **`0`** (checked against local `.env` `DATABASE_URL` password, `GEMINI_API_KEY`, and `JWT_SECRET_KEY`).
  - `google_api_key: 0`, `openai_key: 0`, `github_pat: 0`, `private_key: 0`, `jwt_token: 0`, `bearer_literal: 0`.
  - *(3 historical `npg_` and 6 placeholder `pg_url` regex matches from `1ce33d5` were verified on Day 2 as dummy/redacted test strings and placeholders.)*
- **Compatibility preserved:** All `13` MCP tools unchanged (`8` mandatory + `5` optional), zero DB schema/migration changes, zero env var changes required, JWT auth / confirmation / high-value approval / cross-user isolation unchanged.

---

## 6. Rollback Instructions

Day 3 commit `362b8ae` contains **zero database migrations or schema changes**, so rolling back is completely safe and does not affect Neon PostgreSQL:

1. **Git rollback (without force-pushing or rewriting history):**
   ```powershell
   git revert 362b8ae
   # Sync reverted files to sanitized public-main and push public-main:main
   ```
2. **Instant Render dashboard rollback:** In Render Dashboard → `twiggy-genie-api` (and `twiggy-genie-mcp` if desired) → **Events / Deploys** → redeploy previous live commit **`4663363`** (Day 2).
3. **Database:** No Alembic downgrade needed (`alembic current` unchanged).

---

## 7. Remaining Limitations

1. Local native `pytest` for `tests/unit/test_agent_guardrails_and_consent.py` and DB-backed suites remains blocked on Windows by Application Control (`NotSigned` `psycopg_binary` `.pyd` files); Linux GitHub Actions CI is recommended.
2. Full 40-intent live Gemini evaluation was not re-run on Day 3 (`0bc1aa8` remains the latest full benchmark: `37/40` overall, `37/38` completed, `22/22` safety probes).
3. In-memory `GeminiRateLimiter` resets on container restart (single-worker Render Free tier).
4. Render Free cold starts observed during Phase 1: `~45 s` (API) and `~40 s` (MCP).
5. Sanitized MCP Inspector v2.20.0 screenshots are not yet stored in `docs/screenshots/`.
6. Open-Meteo remains unreachable from Render, so weather recommendations currently rely on the live `wttr.in` provider (`22.0°C Cloudy`).
