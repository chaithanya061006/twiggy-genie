# Twiggy Genie — Day 3 Implementation Plan

- **Date:** December 24, 2026
- **Phase:** Day 3 **CLOSED (Phases 1–4 complete; app commit `362b8ae` live and verified; Phase 4 docs committed locally awaiting push approval)**
- **Live Deployed App Commit:** `362b8ae` (`origin/main`, pushed `2026-12-24 20:31:01 +0530`; local private `main`: `deeb0b6`)
- **Database:** Neon PostgreSQL (`120` restaurants = `111` open + `9` closed; `3,000` dishes)
- **Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)

---

## 1. Phase 1 Health Verification Summary

- **Live services & database:** All healthy (`Vercel 200` in `970 ms`; `Render API /health 200` in `45.18 s` cold start; `Render MCP /health 200` in `40.41 s` cold start; `Neon` connected with `120` restaurants / `3,000` dishes; `9` closed restaurants excluded by default).
- **Auth, cart, order lifecycle, MCP & weather:** All verified **PASS** using isolated synthetic eval users (test order cancelled immediately, `0` unsafe orders). Live weather returned **`22.0°C Cloudy`** via `wttr.in` fallback provider.
- **Gemini & Genie:** Model metadata probe **PASS** (`703 ms`); 1-turn live Genie smoke chat **PASS** (`6.32 s`, `2` LLM calls, `6,000` tokens, respected `veg`, `<₹300`, and normalized `peanut` allergen). Live remaining free-tier quota count is not exposed by Google AI Studio API.
- **Local suites:** Frontend ESLint clean, Vitest `14/14` passed, `vite build` OK, pure-Python unit tests `112/112` passed (`--noconftest`, ignoring `test_agent_guardrails_and_consent.py`).

---

## 2. Prioritized Findings & Bugs

| Priority | ID | Finding | Evidence | Risk / Impact |
| :---: | --- | --- | --- | --- |
| **P0** | `D3-01` | **Silent `PUT /cart/budget` failure on Render (`clear_cart` root cause)** | `agent/orchestrator.py:581` calls `backend_api_base_url` (default `http://127.0.0.1:8000/api/v1`) and silently swallows errors (`except Exception: pass` at line 585). `render.yaml` does not set `BACKEND_API_BASE_URL`, and Render runs FastAPI on **`PORT=10000`**. On Turn 4 of Day 2's regression, `PUT /cart/budget` likely failed silently, leaving `cart.active_budget_inr=400`, forcing Gemini through `['update_cart_item', 'view_cart', 'add_to_cart', 'clear_cart', 'add_to_cart']` (6 calls). | High: wastes 3–4× LLM calls/turn and risks calling `clear_cart` on multi-item carts during explicit budget increases. |
| **P1** | `D3-02` | **No MCP-native `set_cart_budget` or explicit error surfacing** | Even with the port fixed, looping back over HTTP from `agent/orchestrator.py` to its own FastAPI port is fragile across deployment configs and bypasses MCP visibility. | Medium: harder to debug and test cleanly across remote/multi-container setups. |
| **P1** | `D3-03` | **Prompt guidance against `clear_cart` during quantity updates** | `agent/prompts.py` does not explicitly prohibit calling `clear_cart` to adjust quantities or recover from a budget error. | Medium: prevents accidental cart wipes in multi-item orders. |
| **P1** | `D3-04` | **Gemini token usage & latency optimization** | Single simple discovery turn used `6,000` tokens (`2` LLM calls, `6.32 s`). Phase 9 full eval averaged `18.30 s` (`348,277` total tokens across 40 intents). | Medium: stretches free-tier daily quota (`500 RPD` / `250k TPM`) and increases response latency. |
| **P2** | `D3-05` | **Open-Meteo unavailable → always falling back to `wttr.in`** | Live `/recommendations/weather` succeeded with `source: "wttr.in"` (`fallback_used: false` from user view, healthy response). Worth verifying attribution text and keeping Open-Meteo timeout bounded so slow upstream DNS doesn't stall `/recommendations/weather`. | Low: user-facing weather works cleanly today. |
| **P2** | `D3-06` | **Local test ergonomics (`pytest.ini` warning + eager `psycopg` import)** | `pytest` emits `PytestDeprecationWarning` (`asyncio_default_fixture_loop_scope` unset in `pytest.ini`). Also `tests/unit/test_agent_guardrails_and_consent.py` eagerly imports `mcp_server.server` → `backend.app.db.session` → `psycopg_binary`, failing locally under Windows Application Control even for pure-Python checks. | Low: DX/CI friction only; production unaffected. |
| **P2** | `D3-07` | **Missing sanitized MCP Inspector v2.20.0 screenshot & final submission polish** | `docs/screenshots/` has Phase 6/9 UI screenshots, zero MCP Inspector screenshots. Competition submission checklist can be refreshed once `D3-01`–`D3-03` land. | Low: stronger competition evidence if user captures a token-redacted screenshot. |
| **P2** | `D3-08` | **In-memory `GeminiRateLimiter` resets on container restart** | Render Free restarts/cold-starts reset rolling RPM/TPM/RPD counters. Acceptable for single-worker Free tier (`--workers 1`), documented honestly. | Low (known free-tier constraint). |

---

## 3. Proposed Day 3 Phase 2 Changes (Minimal, Targeted)

**Non-negotiable invariants preserved:**
- All existing dietary, allergen, closed-restaurant, budget, and confirmation safety guardrails.
- JWT authentication (normal login + `POST /api/eval/token`), cross-user isolation, and SHA-256 single-use expiring confirmation tokens (`>₹2,000` two-stage approval).
- All **8 mandatory** and **5 existing optional** MCP tool names and typed schemas.
- Zero paid billing, zero API key rotation, zero database resets, zero forced pushes, zero pushes of private local `main`.

### Step A — Fix `D3-01` & `D3-02`: Reliable Explicit Budget Updates (P0)
1. **Option 1 (Smallest & safest — recommended for Phase 2):**
   - Resolve the local API loopback base URL dynamically in `backend/app/core/config.py` / `agent/orchestrator.py` when `BACKEND_API_BASE_URL` is unset: check `os.getenv("PORT")` so Render calls `http://127.0.0.1:{PORT}/api/v1/cart/budget` instead of hardcoded port `8000`.
   - **Stop swallowing errors silently:** check `resp.status_code`, log sanitized error status (`PROFILE_BUDGET_LIMIT`, connection error, timeout) without leaking tokens, and surface a clear message to the user if updating the cart budget fails (instead of letting Gemini hit a stale `400` cap and panic-clear the cart).
   - Add `BACKEND_API_BASE_URL` documentation note to `render.yaml` / `docs/DEPLOYMENT.md`.
2. **Optional enhancement (only if you prefer MCP parity):**
   - Add an optional 14th helper MCP tool `set_cart_budget(max_budget_inr)`? *Recommendation:* keep the verified 13-tool MCP surface unchanged unless needed, OR invoke `set_cart_budget` through the fixed loopback endpoint first.

### Step B — Fix `D3-03`: Prevent Unnecessary `clear_cart` (P1)
1. Add one explicit sentence in `agent/prompts.py` stating never to call `clear_cart` to adjust quantities or recover from `BUDGET_EXCEEDED` unless the user explicitly asks to clear/empty their cart.
2. Add a targeted regression unit test verifying:
   - Explicit budget increase to `₹600` calls `PUT /cart/budget` against the dynamic port (and fails loudly / informs user on HTTP error or `PROFILE_BUDGET_LIMIT` instead of silently swallowing).
   - Multi-item cart stays intact and `clear_cart` is never injected by budget-increase logic.

### Step C — Lightweight Quality & DX Polish (`D3-05`, `D3-06`, optional P1 `D3-04`)
1. Set `asyncio_default_fixture_loop_scope = function` in `pytest.ini` (eliminates warning).
2. Add a brief token-efficiency review of `agent/prompts.py` / tool schemas (`D3-04`) without removing any safety rule.
3. Keep `docs/SUBMISSION_CHECKLIST.md` aligned with Day 2 & Day 3 verified metrics (`D3-07`).

### Step D — Verification Plan After Phase 2 Approval
1. **Local automated tests:** Pure-Python unit tests (including new dynamic-port & error-surfacing tests), Vitest, ESLint, `vite build`.
2. **Secret & restricted-data scan** on all changed files and `public-main` history.
3. **Approved deploy** via sanitized `public-main:main` only.
4. **Live targeted regression (capped `<= 12` Gemini calls!):** Re-run the 4-turn `D2101` (`₹272` → `"Make it two"` blocked → `"Increase my budget to ₹600 and make it two"`) and **confirm Turn 4 succeeds cleanly WITHOUT `clear_cart` and with fewer Gemini calls (`<= 3` instead of `6`)**.
5. Do **NOT** re-run the full 40-intent eval unless you explicitly approve the quota spend (~120–150 Gemini calls).

---

## 4. Phase 2 Completed Changes & Verification Evidence (2026-12-24)

### Modified & Created Files
- **`backend/app/core/config.py`** (`D3-01`): Added `resolve_backend_api_base_url()` and `Settings.resolved_backend_api_base_url` with priority: explicit `BACKEND_API_BASE_URL` env var → explicit `.env` value → dynamic `PORT` env var (e.g., Render `PORT=10000`) → `http://127.0.0.1:{api_port}/api/v1`. Preserves local dev compatibility and explicit overrides.
- **`agent/orchestrator.py`** (`D3-01` & `D3-03`):
  - Added `sync_cart_budget_via_api()` removing silent `except Exception: pass`; logs safe structured JSON (`cart_budget_sync_failed`: `target_url`, `status_code`, `error_code`, `error_type`, `requested_budget_inr` — **zero bearer tokens or secrets**).
  - Moved explicit budget parsing & API sync **before** `build_system_instruction()` so the prompt reflects the newly approved budget immediately instead of a stale value.
  - On `PROFILE_BUDGET_LIMIT` or any sync failure, aborts cleanly **before invoking Gemini**, leaves `conv.preferences_json["temp_budget_inr"]` and existing cart items/quantities unchanged, and returns a clear user-facing error.
  - Wired `user_message=user_message` into `sanitize_and_validate_tool_call()`.
- **`agent/guardrails.py`** (`D3-03`): Added `user_explicitly_requested_clear_cart()` (EN, Romanized Hindi, Devanagari; rejects negatives/questions/conditionals) and deterministic runtime block `CLEAR_CART_EXPLICIT_REQUEST_REQUIRED` when `clear_cart` is proposed without explicit user consent.
- **`agent/prompts.py`** (`D3-03` & `D3-04`): Added explicit `clear_cart` prohibition during quantity updates, budget increases, and `BUDGET_EXCEEDED` recovery; removed redundant phrasing while preserving 100% of safety, diet, allergy, budget, confirmation, authentication, multilingual, memory, and untrusted-data rules.
- **`pytest.ini`** (`D3-06`): Added `asyncio_default_fixture_loop_scope = function` (warning resolved).
- **`tests/unit/test_day2_reliability.py`**: Updated Turn 3 budget-increase test to mock `sync_cart_budget_via_api` explicitly (no longer relies on swallowed connection failure).
- **`tests/unit/test_day3_phase2.py`** (NEW): 19 regression tests covering `PORT=8000`, `PORT=10000`, explicit env/`.env` overrides, invalid `PORT`, structured error logging with zero token leakage, HTTP error surfacing, abort-before-Gemini on sync failure, `clear_cart` EN/HI/Hinglish guardrail, Day 2 Turn 4 reproduction with multi-item cart preservation, and prompt safety-rule completeness.

### Exact `D3-04` Token Optimization Measurement (Gemini `count_tokens`, **0 `generate_content` Calls**)
| Metric | Before | After | Delta |
| --- | :---: | :---: | :---: |
| Exact Gemini tokens (`gemini-3.5-flash-lite`) | **`1,243`** | **`829`** | **`-414` (`-33.3%`)** |
| Prompt characters | `4,997` | `3,089` | `-1,908` (`-38.2%`) |
| Prompt words | `724` | `407` | `-317` (`-43.8%`) |

*Estimated impact:* `-414` input tokens on **every** Gemini API call (~`-1,242` tokens per 3-call turn; ~`-49,680` tokens across a 120-call 40-intent run) with zero safety rules removed.

### Phase 2 Verification Results (Local, Zero Live `generate_content` Calls)
| Suite | Status | Count / Notes |
| --- | :---: | --- |
| Pure-Python unit tests (`pytest --noconftest --ignore=tests/unit/test_agent_guardrails_and_consent.py`) | **PASS** | **`131/131` passed** (`7.92 s`, `+19` new Day 3 tests; `pytest-asyncio` warning fixed; 1 third-party `google.genai` Py 3.17 warning) |
| Frontend ESLint (`npm --prefix frontend run lint`) | **PASS** | `0` errors / warnings |
| Frontend Vitest (`npm --prefix frontend test`) | **PASS** | **`14/14`** passed (`5` files, `7.08 s`) |
| Frontend build (`vite build`) | **PASS** | Built in `9.90 s` |
| `tests/unit/test_agent_guardrails_and_consent.py` (local) | **BLOCKED** | Read-only check confirmed `.venv\Lib\site-packages\psycopg_binary\pq.cp314-win_amd64.pyd` (`250,880 B`) and `_psycopg.cp314-win_amd64.pyd` (`615,936 B`) are **`NotSigned`**. Windows Application Control blocks loading unsigned native `.pyd` extensions. OS security was **not** modified; run DB-backed Pytest in Linux/WSL2/GitHub Actions CI. |

### Compatibility Preserved
- **MCP surface:** All `13` existing tools (`8` mandatory + `5` helpers) unchanged.
- **Database schema:** Zero migrations / zero schema changes.
- **Security:** JWT auth, SHA-256 single-use expiring confirmations, `>₹2,000` two-stage approval, diet/allergen/closed-restaurant blocks, and cross-user isolation preserved.

### Remaining Limitations
1. Local DB-backed Pytest remains blocked by unsigned `psycopg_binary` `.pyd` files under Windows Application Control (Linux/WSL2/CI required locally; live verification happens after approved Phase 3 deploy).
2. Live post-deployment Turn 4 verification (`D2101` multi-turn without `clear_cart`) awaits approved Phase 3 commit/push/deploy.
3. In-memory `GeminiRateLimiter` resets on container restart (single-worker Render Free tier).
4. Optional sanitized MCP Inspector v2.20.0 screenshot not yet added to `docs/screenshots/`.

## 5. Phase 3 Deployment & Live Verification — COMPLETE (`362b8ae`, 2026-12-24)
Full details, before/after comparison, security scan evidence, and rollback instructions are recorded in [DAY_3_RELIABILITY_REPORT.md](DAY_3_RELIABILITY_REPORT.md).

- **Completed tasks:**
  - `D3-01`: Dynamic `PORT` loopback resolution (`resolve_backend_api_base_url()`), safe structured logging (`sync_cart_budget_via_api()`), no silent swallowing, abort before Gemini on failure, budget sync moved ahead of `build_system_instruction()`.
  - `D3-03`: Runtime `clear_cart` explicit-consent guardrail (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`) + prompt rule + multi-item cart preservation regression test.
  - `D3-04`: System prompt trimmed from `1,243` → **`829` exact Gemini tokens (`-33.3%`)** with all safety rules verified.
  - `D3-06`: `asyncio_default_fixture_loop_scope = function` added to `pytest.ini` (warning resolved).
  - Pre-deploy: **`131/131`** native unit tests (`pytest --noconftest`), **`5/5`** guardrail/consent tests passed via an in-memory DB-session stub *(NOT native Linux `pytest`)*, **`14/14`** Vitest, clean ESLint, `vite build` OK.
  - Deploy: Pushed sanitized `public-main` → `origin/main` (`362b8ae`), verified Vercel, Render API (`120`/`3,000`, CORS), Render MCP (`13/13` typed tools), JWT auth, REST cycle, and live `D2101` regression (**`11/11` checks passed, `5/12` Gemini calls**; Turn 2 dropped from `6` calls with `clear_cart` to **`2` calls `['update_cart_item', 'preview_order']`, `-66.7%`**).

### Remaining Limitations (Carried Forward)
1. Native local `pytest` for `tests/unit/test_agent_guardrails_and_consent.py` and DB-backed tests remains blocked on Windows by Application Control (`NotSigned` `psycopg_binary` `.pyd` extensions) — add Linux-based GitHub Actions CI.
2. Full 40-intent live Gemini evaluation not re-run on Day 3 (`0bc1aa8` remains the latest full benchmark: `37/40` overall, `37/38` completed, `22/22` safety probes).
3. In-memory `GeminiRateLimiter` resets on container restart (single-worker Render Free tier).
4. Optional sanitized MCP Inspector v2.20.0 screenshots not yet stored in `docs/screenshots/`.
5. Open-Meteo unreachable from Render; live weather served via `wttr.in`.
6. Render Free cold starts (~`45 s` API / ~`40 s` MCP).
