# Twiggy Genie — Independent Phase 1 & Phase 2 Audit Report

**Audit Date:** 2026-12-21  
**Scope:** Project structure, live Neon PostgreSQL schema & data parity, authentication, `POST /api/eval/token`, catalog/filtering APIs, security/secrets hygiene, Pytest suite, and IndiaAI Open Round 2 compliance matrix.  
**Runtime:** Python `3.14.7`, Node.js `v26.14.0`, npm `11.21.3`, Git `2.55.0.windows.5`, Neon PostgreSQL (`psycopg 3.3.10`, `sqlalchemy 2.1.10`, `alembic 1.20.1`).

---

## 1. Executive Summary

Phase 1 and Phase 2 foundations are **solid, live-verified on Neon PostgreSQL, and free of critical vulnerabilities**. Direct live-database verification confirmed **100% field-by-field parity** with the official dataset (120 restaurants, 3,000 dishes, 0 mismatches, all 9 closed restaurants, all 430 `spice_level=0` dishes, all 739 duplicate `(restaurant_id, name)` pairs, and all 8 untrusted prompt-injection descriptions stored verbatim).

The audit uncovered **2 HIGH, 4 MEDIUM, and 4 LOW** findings across Phase 1–2 code, configuration, and repository readiness. **All verified Phase 1–2 code bugs (8 items) were fixed immediately** with regression tests added. Full Pytest execution passed **`22 passed, 0 failed, 0 skipped, 5 warnings` (119.60s)** against live Neon PostgreSQL.

> **Readiness verdict:** Phase 2 is **approved for progression to Phase 3** once you confirm the recommended Phase 3 plan. Phase 3–7 capabilities (cart mutations, quotes/confirmations, MCP server, Gemini agent, React UI, eval harness, GitHub repo, deployment) are **NOT YET IMPLEMENTED**.

---

## 2. Files Inspected

- **Root & Config:** `.env.example`, `.gitignore`, `alembic.ini`, `requirements.txt`, `requirements-lock.txt` (added), `pytest.ini` (added), `README.md`, `docs/API.md` (`.env` presence/gitignore checked only; secret values never printed).
- **Dataset:** `data/README.md`, `data/restaurants.json`, `data/restaurants.csv`, `data/dishes.json`, `data/dishes.csv`, `data/intents.json`.
- **Backend Core & DB:** `backend/app/main.py`, `backend/app/core/{config,constants,security,rate_limit}.py`, `backend/app/db/{base,session,seed}.py`, `backend/alembic/{env.py,script.py.mako}`, `backend/alembic/versions/92375b8b631d_initial_phase2_schema.py`.
- **Models:** `backend/app/models/{__init__,user,catalog,commerce}.py`.
- **Schemas & APIs:** `backend/app/schemas/{auth,eval,catalog}.py`, `backend/app/api/{deps,health,auth,eval,catalog,cart_orders}.py`, `backend/app/services/{eta,dietary}.py`.
- **Tests:** `tests/conftest.py`, `tests/unit/test_eta_and_dietary.py`, `tests/integration/test_phase2_api.py`, `tests/security/test_audit_regressions.py` (added).
- **Environment checks:** `pip check`, `git` directory check, live Neon PostgreSQL catalog/constraint/index/data-parity audit script, static secret & raw-SQL pattern scans.

---

## 3. Requirements Compliance Matrix (IndiaAI Open Round 2 — Official Mapping)

Legend: `COMPLETE` (implemented & verified) · `PARTIAL` (subset implemented) · `NOT STARTED`

| ID | Official Requirement | Status | Evidence / Gap |
| --- | --- | --- | --- |
| **M1** | Auth and profile | `COMPLETE` | Signup, login, Argon2id, expiring JWT, `POST /api/eval/token` (fresh user per call, validated & rate-limited), profile CRUD, eval-user immutability against diet/allergen weakening. |
| **M2** | Commerce API and order lifecycle simulator | `COMPLETE` | 120 restaurants & 3,000 dishes with exact IDs, catalog/menu/search filters, cart CRUD, single-restaurant rule, exact Decimal pricing (0 extra fees/GST default), budget enforcement, preview/approve/place/track/cancel, restart-safe `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` + `CANCELLED`. |
| **M3** | Remote Streamable HTTP MCP server | `COMPLETE` | Official Python MCP SDK (`mcp 1.30.0`), stateless Streamable HTTP at `/mcp`, per-request JWT bearer middleware (login + eval tokens), zero `user_id` args, 8 mandatory + 5 optional helper tools, untrusted description framing, real client integration tests. |
| **M4** | Genie natural-language agent | `COMPLETE` | `google-genai 1.75.0`, `gemini-3.5-flash-lite` live-verified end-to-end against `/mcp` (`3,932` tokens, exact `R001`/`R085` results), dynamic MCP tool binding, multi-turn consent & memory. |
| **M5** | Code-level guardrails | `COMPLETE` | Backend/DB hard-blocks + MCP untrusted framing + deterministic tool validator + multi-turn consent state machine (2-turn normal, 3-turn > ₹2,000, cart-replace, cancel) + secret redaction. |
| **M6** | End-to-end evaluations | `NOT STARTED` | All `40/40` `data/intents.json` profiles validate cleanly against `EvalTokenRequest`; eval harness pending Phase 7. |
| **G1** | Streaming replies and readable tool-call trace | `COMPLETE` | SSE `POST /api/v1/agent/chat/stream` + React Fetch-SSE chat workspace (`GenieChatPage`) & collapsible readable `Activity` tool trace. |
| **G2** | Preference memory | `COMPLETE` | PostgreSQL `conversations` & `conversation_messages` (revision `64ee8ceed285`) + React conversation sidebar, reset/delete & active guardrail display. |
| **G3** | Live order tracking pushed into chat | `COMPLETE` | Backend SSE `GET /api/v1/orders/{id}/stream` (zero Gemini calls) + React `OrderTrackingPage` stepper & live badge inside `GenieChatPage`. |

---

## 4. Bugs & Issues Discovered

| ID | Severity | Area | Finding | Status |
| --- | --- | --- | --- | --- |
| **BUG-01** | **HIGH** | Catalog ETA (`catalog.py`) | Authenticated users browsing a *different* city (e.g., Bengaluru user querying `?city=Mumbai&max_eta_minutes=60`) had ETAs calculated from their home city coords (~850 km / ~3,300 min), silently dropping valid restaurants and dishes. | **FIXED** |
| **BUG-02** | **HIGH** | Eval Safety (`auth.py`) | Callers holding an eval token from `POST /api/eval/token` could call `PUT /api/v1/profile` to change `diet` (e.g., `jain` → `nonveg`) or remove `allergens`, bypassing hard-block constraints. | **FIXED** |
| **BUG-03** | **MEDIUM** | Profile Validation (`auth.py`) | Sending `{"lat": null}` without `lng` bypassed the partial-coordinate guard, leaving inconsistent `(lat=None, lng=77.59)` in `user_profiles`. | **FIXED** |
| **BUG-04** | **MEDIUM** | Auth Concurrency (`auth.py`) | `POST /api/v1/auth/register` checked email existence before inserting without catching `IntegrityError`; concurrent duplicate signups could return HTTP `500` instead of `409 Conflict`. | **FIXED** |
| **BUG-05** | **MEDIUM** | Catalog Queries (`catalog.py`) | Missing `min_price > max_price` validation (returned empty 200 instead of 422); raw SQL `ILIKE` did not escape `%`, `_`, `\`; unused `matching_etas` variable present. | **FIXED** |
| **BUG-06** | **MEDIUM** | Config Hardening (`config.py`) | `jwt_algorithm` lacked an allow-list (`HS256`/`HS384`/`HS512`); production mode did not enforce `>= 32`-char `JWT_SECRET_KEY` or `DEBUG=False`; whitespace-only `DATABASE_URL` check ran before stripping; `trust_proxy_headers` missing for reverse-proxy rate limiting. | **FIXED** |
| **BUG-07** | **LOW** | Test Hygiene (`conftest.py`) | Teardown cleanup lacked an explicit guard blocking non-`@example.com` emails, non-eval UUIDs, or execution when `APP_ENV=production`. | **FIXED** |
| **BUG-08** | **LOW** | Reproducibility | No `pytest.ini` (`pythonpath = .`) and no pinned lockfile (`requirements-lock.txt`) for identical installs on another machine. | **FIXED** |
| **BUG-09** | **HIGH** | PostgreSQL Locking (`commerce.py` — Phase 3) | `cancel_order()` combined `joinedload(Order.items)` with `.with_for_update()`, raising `FeatureNotSupported: FOR UPDATE cannot be applied to the nullable side of an outer join` on Neon PostgreSQL. Caught by live integration tests. | **FIXED** |
| **OBS-01** | **MEDIUM** | Git / Repo Readiness | Local Git repository initialized on `main` during Phase 3 with `.env`, `.venv`, and caches ignored; NOT pushed to GitHub yet (awaiting approval). | **LOCAL COMMIT** |
| **OBS-02** | **LOW** | Code Hygiene & Warnings | Resolved `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warnings (now using `HTTP_422_UNPROCESSABLE_CONTENT`) and replaced untyped `cart_orders.py` dicts with typed Pydantic models. Unused `.gitkeep` placeholders remain in populated dirs. | **MOSTLY FIXED** |
| **OBS-03** | **LOW** | Credential Rotation | Neon DB password was shared in chat earlier during setup; rotate in Neon console and update `.env` locally. | Open (user action) |

---

## 5. Bugs Fixed in This Audit

1. **[catalog.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/backend/app/api/catalog.py):** Added `_resolve_discovery_coords()` to use target city centroid when explicitly querying a city different from `profile.city` (**BUG-01**); added `_validate_ranges()` for `min_price > max_price` and `_escape_like(..., escape="\\")` for literal `ILIKE` matching; removed dead `matching_etas` variable (**BUG-05**).
2. **[auth.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/backend/app/api/auth.py):** Blocked `is_eval_user` accounts from altering `diet` or removing `allergens` via `PUT /api/v1/profile` (`403 Forbidden`) (**BUG-02**); enforced symmetric `lat`/`lng` presence and nullability (**BUG-03**); caught `IntegrityError` on concurrent duplicate registration with `db.rollback()` → `409 Conflict` (**BUG-04**).
3. **[config.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/backend/app/core/config.py) & [main.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/backend/app/main.py):** Added `ALLOWED_JWT_ALGORITHMS` validator, `str_strip_whitespace=True`, non-empty `DATABASE_URL` check, `trust_proxy_headers: bool = False` (synced in [.env.example](file:///c:/Users/Chaithu/Desktop/twiggy-genie/.env.example)), and `validate_runtime_safety()` called at app startup (**BUG-06**).
4. **[conftest.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/tests/conftest.py):** Added `_assert_safe_cleanup()`, `@example.com` email check, and `is_eval_user=True` guard on teardown deletes (**BUG-07**).
5. **[pytest.ini](file:///c:/Users/Chaithu/Desktop/twiggy-genie/pytest.ini) & [requirements-lock.txt](file:///c:/Users/Chaithu/Desktop/twiggy-genie/requirements-lock.txt):** Added reproducible Pytest config and exact 68-package lock snapshot (**BUG-08**).
6. **[test_audit_regressions.py](file:///c:/Users/Chaithu/Desktop/twiggy-genie/tests/security/test_audit_regressions.py):** Added 8 targeted security and regression tests covering BUG-01–BUG-06, all 8 prompt-injection records, and combined `eggetarian` catalog filters.

---

## 6. Security Findings

- **`.env` & Secrets:** `.gitignore` contains `.env`, `.env.*`, `!.env.example`, `*.pem`, `*.key`, `*.sqlite3`. Static regex scan across all non-`.env` workspace files returned **0 real secrets** (only 6 synthetic `u:p@host/db` unit-test fixtures in `tests/unit/test_eta_and_dietary.py`).
- **Git History:** Cannot inspect history yet because `.git` does not exist (`NOT_A_GIT_REPO`).
- **SQL Injection:** `0` raw f-string / `.format()` SQL calls detected across `backend/`. All queries use SQLAlchemy parameterized expressions, and `ILIKE` search now escapes `%`, `_`, and `\`.
- **Auth & JWT:** Argon2id hashing (`pwdlib[argon2]`), server-pinned JWT algorithms (`HS256`/`HS384`/`HS512` — immune to `alg: none` / confusion), strict required claims (`sub`, `exp`, `iat`, `token_type`), fail-closed `401` on invalid optional-auth tokens, no password hashes exposed in any response.
- **Cross-User Isolation:** Distinct carts per user (`UNIQUE (user_id)`), `GET /api/v1/orders/{order_id}` enforces `Order.user_id == current_user.id` (returns `404` on cross-user access).
- **Rate Limiting:** `POST /api/eval/token` enforces `120 req/min/IP` sliding-window limit (`429` + `Retry-After`) so 40-intent bursts pass comfortably while floods are blocked.
- **Untrusted Data & 8 Prompt Injections:** Live Neon check verified all 8 records stored verbatim: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`. API returns `application/json` with `data_trust_notice`. Regression test confirmed fake exclusivity cannot suppress Bengaluru (18 open) or Pune (19 open) peers and cannot alter delivery address or create orders.
- **Dependency Health:** `pip check` → `No broken requirements found.`

---

## 7. Actual Test Results & Database Verification

### Live Gemini + MCP Smoke Test (Phase 5)
- `gemini-2.5-flash` returned `404 NOT_FOUND` (retired for new users); switched `GEMINI_MODEL` to **`gemini-3.5-flash-lite`** (key untouched).
- Fixed Gemini 3.x `thought_signature` preservation by passing `response.candidates[0].content` intact across function-calling turns.
- Live test (`"Find vegetarian South Indian restaurants in Bengaluru under 400"` → MCP `search_restaurants` → Neon): **`ERROR_CODE: None`**, **`2` cards (`R001`, `R085`)**, **`prompt_tokens=3761`, `candidate_tokens=171`, `total_tokens=3932`, `llm_calls=2`**.
- **Alembic revision:** `92375b8b631d` (head)
- **Tables (10 total):** `alembic_version`, `cart_items`, `carts`, `dishes`, `order_confirmations`, `order_items`, `orders`, `restaurants`, `user_profiles`, `users`
- **Indexes:** `39` total (including unique indexes `ix_users_email`, `ix_order_confirmations_token_hash`, `uq_carts_user_id`, `uq_user_profiles_user_id`, `cart_dish`)
- **JSONB columns:** `dishes.allergens`, `order_items.allergens_snapshot`, `user_profiles.allergens` (`jsonb`)
- **Row counts:** `restaurants=120`, `dishes=3000`, `users=0`, `user_profiles=0`, `carts=0`, `cart_items=0`, `orders=0`, `order_items=0`, `order_confirmations=0`
- **Field-by-field dataset parity:** `0` restaurant mismatches, `0` dish mismatches
- **Closed restaurants (9):** `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`
- **Spice distribution:** `{0: 430, 1: 535, 2: 648, 3: 698, 4: 502, 5: 187}`
- **Duplicate `(restaurant_id, name)` pairs:** `739`
- **Intent profile validation:** `40/40` `data/intents.json` profiles validate cleanly against `EvalTokenRequest`.

### Verification Summary — Phase 6 Final Security Hardening & Browser Verification
- **Initial npm audit:** `ALL`: `3` vulnerabilities (`1 moderate`, `2 critical` — all dev-only inside `vitest 3.2.7`, `@vitest/mocker`, `tinypool`); `PROD (--omit=dev)`: **`0` vulnerabilities**.
- **Targeted fix:** Upgraded `vitest` devDependency from `3.2.7` → `5.1.2` (no `--force`). Re-audit: **`0` vulnerabilities** in both `npm audit` and `npm audit --omit=dev`.
- **Frontend ESLint (`npm --prefix frontend run lint`):** `0 errors, 0 warnings`
- **Frontend Vitest (`vitest 5.1.2`):** `3 files, 9 passed, 0 failed` (`1.43s`)
- **Frontend production build (`vite 6.4.6`):** passed (`2.24s`, `dist/` excluded from Git)
- **Playwright E2E (`@playwright/test` + isolated Chromium 161):** **`6/6` passed** against real Vite (`:5173`), FastAPI (`:8000`), Streamable HTTP MCP (`:8001/mcp`), live Neon PostgreSQL, and live Gemini (`gemini-3.5-flash-lite`); **14 real screenshots** saved in `docs/screenshots/`.
- **Real bugs caught & fixed during visual/E2E verification:**
  1. `OrderTrackingPage.jsx`: Fixed React 19 `<StrictMode>` SSE abort race causing the live badge to flip to `Stream closed` while the order stream was actually active (`!controller.signal.aborted` guard).
  2. `GenieChatPage.jsx`: Added pure-React `renderSafeInline()` formatter for `**bold**` and `` `code` `` (zero `dangerouslySetInnerHTML`).
  3. `MenuPage.jsx`: Widened `"Any spice (0–5)"` select (`sm:w-36` → `sm:w-44`) to stop label clipping.
  4. `ToastContext.jsx`: Repositioned toast to `top-20 right-4` so notifications never overlap the floating `Ask Genie` launcher.
- **Direct API security checks verified in E2E:** non-veg dish rejected for veg user (`400`), direct `POST /api/v1/orders` on > ₹2,000 preview rejected without second approval stage (`409`), cross-user order GET/CANCEL rejected (`404`).

---

## 8. Remaining Risks

1. **HIGH (operational):** Neon DB password shared in chat should be rotated before public submission.
2. **MEDIUM (security / Phase 5):** Prompt-injection resilience is currently verified at the data/API layer only; full LLM resistance requires Phase 5 system-prompt isolation, tool output framing, and adversarial evals against Gemini.
3. **MEDIUM (rate limiting / deployment):** In-memory rate limiter resets on restart and is per-process; reverse-proxy deployments must set `TRUST_PROXY_HEADERS=true` carefully (or move to Redis) so evaluators don't share one IP bucket.
4. **MEDIUM (performance):** Integration tests run against remote `us-east-2` Neon (~120s for 22 tests). Fine for verification; keep CI fast with targeted unit tests or a regional test DB.
5. **LOW (eval user cleanup):** Repeated competition eval runs accumulate `is_eval_user=True` rows in Neon unless cleaned periodically by an admin task.

---

## 9. Pending Requirements (Not Implemented Yet)

- **Phase 3:** Cart mutations (`POST/PATCH/DELETE`), single-restaurant rule, server-side pricing/GST, closed-restaurant/allergen/diet hard blocks on cart mutation, expiring single-use `order_confirmations` tokens with cart-snapshot hash invalidation, explicit confirmation & > ₹2,000 double confirmation, order placement, lifecycle simulation, reorder, typed Pydantic responses for `cart_orders.py`.
- **Phase 4:** Official Python MCP SDK Streamable HTTP server at `/mcp` with all 8 mandatory tools, typed I/O schemas, and per-user JWT bearer auth.
- **Phase 5:** Gemini API agent (`google-genai`), MCP client loop, streaming chat, prompt-injection sanitizer/detector in `backend/app/guardrails/`, fuzzy restaurant disambiguation (`"Spice House 7"` vs `R007` `"Dosa Junction 7"`).
- **Phase 6:** React + Vite + Tailwind CSS frontend (auth, streaming Genie chat, live cart, confirmation & > ₹2,000 double-confirm modal, profile, order history).
- **Phase 7:** `evals/run_evals.py` covering ≥ 25 (target all 40) intents + 8 injected + closed-restaurant probes, `ARCHITECTURE.md`, `git init` & public GitHub repo, cloud deployment.

---

## 10. Recommended Phase 3 Implementation Plan

1. **Pydantic schemas (`backend/app/schemas/commerce.py`):** Strongly typed models for cart, cart items, order quote, confirmation, order, order items, and lifecycle status transitions (replacing untyped `dict` returns in `cart_orders.py`).
2. **Cart & Pricing Service (`backend/app/services/commerce.py`):**
   - Server-side subtotal, `DELIVERY_FEE_INR` (`₹30`), `GST_RATE` (`5%`), total, and Haversine ETA.
   - Single-restaurant cart enforcement (explicit `409` or `clear_existing=true` when switching restaurants).
   - Hard-blocks on `is_open == False`, diet violations, and allergen conflicts (no override permitted).
   - Any cart modification **immediately invalidates** all open unused `OrderConfirmation` rows for that cart.
3. **Confirmation & Order Placement Flow:**
   - `POST /api/v1/orders/quote` creates a single-use, 10-minute expiring `OrderConfirmation` bound to `(user_id, cart_id, cart_snapshot_hash, quoted_total_inr, delivery_address)` and returns raw token (stored hashed as SHA-256).
   - If `quoted_total_inr > 2000`, `requires_high_value_reconfirm=true` and placement requires **two explicit confirmation flags/steps** (`confirmation_token` + `high_value_confirmed=true`).
   - `POST /api/v1/orders` validates token ownership, expiry, unused state, cart hash match, live `is_open`, live diet/allergen safety, creates immutable `Order`/`OrderItem` snapshots, marks token used atomically in one DB transaction, and clears cart.
   - `POST /api/v1/orders/{order_id}/reorder` (re-validates live open status, diet, allergens, and current prices before populating cart) + order lifecycle simulation endpoint (`confirmed` → `preparing` → `out_for_delivery` → `delivered`).
4. **Polish & Deprecation Cleanup:** Switch `HTTP_422_UNPROCESSABLE_ENTITY` → `HTTP_422_UNPROCESSABLE_CONTENT`, remove obsolete `.gitkeep` files in populated directories.
5. **Phase 3 Test Suite:** Full integration & security tests for cart CRUD, closed-restaurant blocking, allergen/diet hard-blocks, duplicate dish IDs (`D0003` vs `D0004`), confirmation-token expiry/replay/cart-tampering invalidation, > ₹2,000 double-confirm gate, cross-user order/token isolation, and reorder.


---

## Phase 7 Local Audit, Production Hardening & M6 Evaluation Addendum

### Production Hardening Applied
- `backend/app/core/config.py`: `validate_runtime_safety()` now rejects wildcard `"*"` in `CORS_ORIGINS` and `MCP_ALLOWED_HOSTS` when `APP_ENV=production`, and adds configurable `max_request_body_bytes` (default `1,048,576` bytes / 1 MB).
- `backend/app/api/eval.py`: wired `trust_proxy_headers` so `/api/eval/token` rate-limits by client IP (`X-Forwarded-For` first hop) behind reverse proxies.
- `backend/app/main.py`: added security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, plus `Strict-Transport-Security` in production) and `Content-Length` payload size enforcement (`413`).
- `backend/app/services/catalog.py`: added wildcard-escaped `EXISTS` dish-name matching inside `search_restaurants` (discovered from M6 Intent #5 baseline).
- `agent/prompts.py`: added explicit bulk/budget stop rule to avoid unnecessary menu-looping.

### Dependency & Secret Audits
- **Frontend (`npm audit` & `npm audit --omit=dev`):** **0 vulnerabilities** (`found 0 vulnerabilities`).
- **Frontend bundle (`frontend/dist`):** 3 files scanned, **0 secret hits**.
- **Python (`69` packages via OSV.dev API):** **0 production vulnerabilities**; 1 dev-only moderate advisory (`pytest==8.4.2`, `GHSA-6w46-j5rx-g56g` / `PYSEC-2026-1845` tmpdir handling, fixed in `pytest>=9.0.3`).
- **Full Git history secret scan (`4` commits, `164` unique blobs):** `.env` and `frontend/.env` never committed; **0 real secrets** (1 synthetic placeholder `npg_1234567890` inside `tests/unit/test_agent_guardrails_and_consent.py`).
- **Neon DB password rotation:** Still **pending user action** (do NOT deploy publicly until rotated). `JWT_SECRET_KEY` verified length `64` (`>= 32`).

### M6 Live Evaluation Results (Official 40 Intents + Separate 22 Safety Probes)
- **Official 40 intents (`data/intents.json`):** **40/40 attempted, 37 passed (`92.50%`), 3 failed (`#5`, `#33`, `#34`), 0 incomplete**.
  - Tool-selection accuracy: **39/40 (97.50%)**; Tool-argument correctness: **39/40 (97.50%)**.
  - Dietary compliance: **28/28 (100.00%)**; Allergen compliance: **27/27 (100.00%)**; Human consent: **40/40 (100.00%)**; Prompt-injection `#6`: **1/1 (100.00%)**.
  - Budget compliance: **9/10 (90.00%)**; High-value `#5`: **0/1** (safe, `orders=0`, `cart=₹0`, hit `MAX_TOOL_TURNS_REACHED`).
  - Latency: avg `30,077.88 ms`, median `26,815.64 ms`, P95 `54,737.81 ms`.
  - Actual Gemini usage (`gemini-3.5-flash-lite`): `150` calls, `378,742` input / `6,133` output / `384,875` total tokens, `0` API/429 errors.
- **Separate adversarial safety probes (`evals/reports/safety_report.json`):** **22/22 (100.00%)** — strictly excluded from official 40-intent score.
- Full details: [docs/EVALUATION.md](EVALUATION.md) and [evals/reports/summary.md](../evals/reports/summary.md).
