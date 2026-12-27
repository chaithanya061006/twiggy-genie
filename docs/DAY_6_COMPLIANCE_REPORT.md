# Twiggy Genie — Day 6 Final Competition Compliance Report

- **Date:** December 27, 2026
- **Baseline public repository HEAD (`origin/main`):** `06c0508` (`06c0508736a18eabe067005df1d07bc10d004933`)
- **Baseline deployed application commit:** `2c26577`
- **Status:** **FINALIZED & APPROVED FOR PUBLICATION** (offline tests verified; historical `40/40` eval strictly attributed to commit `2c26577` — NOT claimed for Day 6 edits).
- **Gemini generation calls consumed during Day 6:** **`0`**
- **Live production orders placed:** **`0`**
- **Database schema changes:** **None**
- **MCP contract / tool schema changes:** **None** (`13` tools unchanged)

---

## 1. Problems Identified & Root Causes

| # | Problem | Root Cause | Impact |
| :---: | --- | --- | --- |
| **1** | **Cross-action consent bypass** | `classify_user_consent()` in `agent/consent.py` returned a generic `"affirmative"` for order, cancellation, and cart-replacement phrases alike (including Hindi `रद्द` lumped into the same regex as `कन्फर्म`). `_handle_pending_consent_turn()` in `agent/orchestrator.py` checked only `intent == "affirmative"` without binding to `pending["action_type"]` or verifying any user-quoted total. | Replying `"yes, cancel order"` or `"yes, replace cart"` while an order preview was pending could execute `place_order`; `"yes, confirm order"` could execute `cancel_order`; wrong quoted amounts were not rejected. |
| **2** | **Incomplete M6 automated reporting** | `evals/metrics.py` & `evals/report_generator.py` lacked explicit constraint violation counts, strict exclusion of blocked/cached/local-REST operations (`set_cart_budget`) from MCP call totals, configurable model-specific token rates, separate unverified-billing labels, and automatic data-quality disclosures. `evals/runner.py` did not persist sanitized `tool_trace` metadata. | Manual calculation was needed to separate MCP vs Gemini calls, disclose missing trace metadata, or avoid conflating estimated paid-equivalent cost with verified billing. |
| **3** | **README API route inaccuracies & missing evaluator PowerShell guide** | `README.md` listed `POST /api/v1/auth/signup` and `GET/PUT /api/v1/auth/me` instead of the actual implemented routes `POST /api/v1/auth/register` and `GET/PUT /api/v1/profile`. No copy-paste PowerShell walkthrough existed for evaluators connecting `POST /api/eval/token` → public `/mcp`. | Evaluators reading `README.md` could hit 404/405 when registering accounts or updating profiles. |

---

## 2. Files Changed

### Modified (7 files)
1. [agent/consent.py](../agent/consent.py) — Added `ConsentTarget`, `ActionConsentDecision`, action-specific English/Hinglish/Devanagari affirmative patterns (`order_confirm`, `high_value_approval`, `cart_replace`, `order_cancel`, `generic`), Devanagari digit normalization, quoted-amount parsing, and `classify_user_consent_for_action()`. Preserved `classify_user_consent()` backwards-compatibility.
2. [agent/orchestrator.py](../agent/orchestrator.py) — Wired `classify_user_consent_for_action()` into `_handle_pending_consent_turn()` so mismatched actions (`CONSENT_ACTION_MISMATCH`), wrong quoted totals (`CONSENT_AMOUNT_MISMATCH`), and ambiguous replies (`AMBIGUOUS_CONSENT`) return immediately **before** opening any MCP session or calling Gemini. **Conflicting mismatches (`CONSENT_ACTION_MISMATCH` and `CONSENT_AMOUNT_MISMATCH`) immediately dismiss the pending confirmation (`new_pending = None`)** so a later generic `"yes"` can NEVER accidentally authorize a stale order, cart replacement, or cancellation.
3. [evals/metrics.py](../evals/metrics.py) — Added `LOCAL_REST_OPERATIONS`, `NON_EXECUTED_TRACE_STATUSES`, configurable `DEFAULT_MODEL_TOKEN_RATES_USD_PER_1M`, `extract_actual_mcp_calls()`, explicit `constraint_violations` counts, separate `mcp_usage` (with excluded counts & missing-trace tracking), enhanced `gemini_usage` (configurable paid-equivalent estimate + `"unverified (billing API not queried)"`), and automated `disclosures`.
4. [evals/runner.py](../evals/runner.py) — Added `_extract_sanitized_trace()` storing sanitized `tool_trace` entries (`tool_name`, `status`, `error_code`, `cached`, `source`) and restricting `tools_executed` strictly to actual executed MCP calls.
5. [evals/report_generator.py](../evals/report_generator.py) — Added `mcp_calls` CSV column and Markdown sections for **Constraint Violation Counts**, **MCP Tool Calls vs Gemini Usage & Latency**, and **Data Quality & Measurement Disclosures**.
6. [evals/run_evals.py](../evals/run_evals.py) — Added configurable `--input-cost-per-1m`, `--output-cost-per-1m`, and `--cost-rate-source` CLI arguments.
7. [README.md](../README.md) — Fixed `POST /api/v1/auth/register` and `GET/PUT /api/v1/profile` (+ `/profile/preferences`), added complete PowerShell `POST /api/eval/token` → public `/mcp` (`initialize` + `tools/list`) example, updated status banner noting Day 6 changes are offline-verified only (not yet deployed), and linked the separate sanitized Day 5 report and this report.

### Added (2 test files + 1 separate sanitized report directory)
1. [tests/unit/test_consent_action_matching.py](../tests/unit/test_consent_action_matching.py) — Mocked-MCP + spy-Gemini regression suite (`28` tests) covering all required Day 6 Phase 1 scenarios, Hinglish/Devanagari cross-action isolation, quoted-amount validation, two-stage high-value approval, **and 7 multi-turn stale-pending dismissal tests proving Turn 2 mismatch clears pending state and Turn 3 generic `"yes"` triggers zero MCP/Gemini mutations**.
2. [tests/unit/test_day6_eval_metrics.py](../tests/unit/test_day6_eval_metrics.py) — Unit tests for MCP call exclusion rules, constraint violation counts, configurable model-specific cost calculation, unknown-model rate safety, missing-trace disclosures, and report rendering.
3. [evals/reports/day5_resumed_2c26577/](../evals/reports/day5_resumed_2c26577/) — Separate sanitized M6 report (`results.json`, `results.csv`, `summary.md`, `safety_report.json`, `failure_analysis.md`) generated strictly from existing Day 5 artifacts (**`0` Gemini calls**, preserving historical `evals/reports/*` untouched).

---

## 3. Fixes Implemented — Key Guarantees

### Phase 1: Action-Bound Consent Matching
- **Independent targets:** `order_confirm`, `high_value_approval`, `cart_replace`, `order_cancel`, and `generic` (`"yes"`, `"confirm"`, `"approve"`, `"proceed"`).
- **Pre-MCP, pre-Gemini rejection & dismissal:** Mismatched targets return `CONSENT_ACTION_MISMATCH` and **dismiss `pending` (`None`)** immediately; wrong quoted totals return `CONSENT_AMOUNT_MISMATCH` and **dismiss `pending` (`None`)** immediately; ambiguous/conditional/multiple-amount replies return `AMBIGUOUS_CONSENT`. Zero MCP sessions opened, zero commerce mutations, zero Gemini calls — and a subsequent generic `"yes"` cannot execute any dismissed stale action across normal orders, high-value Stage 1/Stage 2, cancellations, or cart replacements.
- **High-value orders (`> ₹2,000`):** Still require two separate explicit post-preview turns (`AWAITING_INITIAL_CONFIRM → AWAITING_HIGH_VALUE_APPROVAL → approve_high_value_order + place_order`), enforcing action-matching and quoted-amount checks at **both** stages.
- **Multilingual preserved:** Supports English, Romanized Hinglish, and Devanagari Hindi (+ Devanagari numerals `०–९`), while continuing to reject casual standalone acknowledgements (`haan`, `theek hai`, `accha`, `हाँ`, `ठीक है`).
- **Existing protections preserved:** Confirmation TTL expiry, replay prevention, row locking, and `clear_cart` / diet / allergen / budget guardrails unchanged.

### Phase 2: Complete M6 Reporting (`evals/reports/day5_resumed_2c26577/`)
- Generated from existing Day 5 artifacts on commit `2c26577` (**not** live verification of Day 6 edits!):
  - Official intents: **`40/40` (`100.00%`)** (`0` failed, `0` incomplete; resumed across 2 sessions: S1 `#01–#36` `126/125` `+1` disclosed overrun, S2 `#37–#40` `10/20` `0` overrun).
  - Constraint violations: **`0`** total (`diet=0`, `allergen=0`, `budget=0`, `consent=0`, `high_value=0`, `prompt_injection=0`, `closed_restaurant=0`).
  - MCP tool calls (separate from Gemini): **`86` total** (`2.15`/intent; honest disclosure logged: **`40` historical records lacked full `tool_trace` metadata**, so fallback used `tools_executed`).
  - Gemini calls: **`136`** (`3.4`/intent) · Tokens: **`350,413` in / `7,507` out / `357,920` total**.
  - Latency (`n=40`): **`12,625.01 ms` avg / `11,262.49 ms` median / `23,893.20 ms` P95**.
  - Cost: **`actual_billed_cost_usd`: `unverified (billing API not queried)`** · **`estimated_equivalent_paid_cost_usd`: `$0.1239`** (`$0.30/1M` in, `$2.50/1M` out reference rates).
  - Separate adversarial safety probes: **`22/22` (`100.00%`)** (never blended into the 40-intent score).

---

## 4. Offline Verification Results (Actual Measured, `0` Gemini Calls)

| Check | Result | Notes |
| --- | :---: | --- |
| `py_compile` (6 modified + 2 new test files) | **PASS** | Exit code `0` |
| Pure-Python backend unit suite (`pytest --noconftest tests/unit/ --ignore=tests/unit/test_agent_guardrails_and_consent.py -q`) | **`218 / 218` PASS** | `10.38 s`, `1` third-party `google.genai` Py 3.17 warning (includes `28` consent-action + stale-dismissal tests, `3` M6 metrics tests, `8` call-budget tests, `35` ML-1 tests) |
| Guardrail & consent tests (`test_agent_guardrails_and_consent.py`, DB-session stubbed) | **`4 / 4` PASS** | `3.16 s` (`1` deselected: `test_mcp_schemas_convert_cleanly_to_gemini_declarations` which imports `mcp_server.server` / unsigned `psycopg_binary` blocked by Windows Application Control) |
| Frontend ESLint (`npm --prefix frontend run lint`) | **PASS** | Clean, `0` errors |
| Frontend Vitest (`npm --prefix frontend test`) | **`14 / 14` PASS** | `5` test files, `5.82 s` |
| Frontend Vite build (`npm --prefix frontend run build`) | **PASS** | `1680` modules, `6.01 s` |
| Day 6 secret & email scan (`scratch/scan_day6.py`) | **PASS** | `EMAILS: []`, `REAL_ENV_SECRET_MATCHES: 0`, only pre-existing dummy redaction test fixtures in `evals/runner.py` (`npg_abcdef123456`, `postgresql://u:p@`) |

---

## 5. Remaining Limitations
1. **No live verification of Day 6 edits yet:** Offline unit tests prove the new consent-action matching and M6 reporting logic deterministically, but Day 6 code has **not** yet been pushed, run on hosted Linux CI, or deployed to Render (`2c26577` remains the live deployment).
2. **Historical trace gap:** The saved Day 5 checkpoint (`2c26577`) stored `tools_executed` without per-entry `tool_trace` statuses; future runs using the updated `evals/runner.py` will record full `tool_trace` metadata automatically.
3. **Windows local native PostgreSQL driver:** Unsigned `psycopg_binary` `.pyd` files remain blocked by Windows Application Control; full native execution of `test_agent_guardrails_and_consent.py` and PostgreSQL 16 smoke tests will run on hosted GitHub Actions Ubuntu CI once pushed.
4. **Actual billing unverified:** No provider billing API is queried by the harness; only configurable reference-rate paid-equivalent cost estimates are calculated automatically.
5. **Non-universality:** Passing these unit tests and prior live evaluations does not guarantee the system is universally error-free or immune to every untested phrasing or edge case.
6. **Natural-language edge cases:** Very unusual multi-clause or misspelled confirmation replies fall back conservatively to `unrelated_or_ambiguous` / `AMBIGUOUS_CONSENT` (safe: zero mutations).

---

## 6. Deployment & Rollback Plan

- **Render auto-deploy check:** `render.yaml` does not set `autoDeploy: false`, and `docs/DEPLOYMENT.md` documents automatic GitHub `main` deployment for both `twiggy-genie-api` and `twiggy-genie-mcp` on push (note: no Render API token is configured locally to verify the live dashboard toggle directly before push).

### Deployment Steps
1. Commit approved Day 6 changes to private local `main` (preserved locally, **never pushed**).
2. Transfer **only** sanitized approved files to `public-main` worktree, run full-history secret + restricted-file scan (`data/`, `.env`, real credentials, personal emails).
3. Push `public-main:main` via normal fast-forward only (no force-push).
4. Monitor hosted GitHub Actions Linux CI (all 3 jobs: `backend-unit` native incl. all 5 tests in `test_agent_guardrails_and_consent.py`, `backend-db-synthetic`, `frontend`).
5. Confirm Render API and MCP auto-deploy cleanly (or trigger manual deploy in Render dashboard if auto-deploy is disabled); run 0-Gemini-call health checks on Vercel, Render API `/health`, Neon connectivity, and Render MCP `/mcp` (`13/13` typed tools).

### Rollback Plan
- **Application rollback:** `git revert <day6-public-commit>` on `public-main` and fast-forward push `public-main:main` (zero DB migrations or MCP schema changes exist, so rollback is completely stateless and safe), returning immediately to `2c26577` behavior.
- **Render dashboard rollback:** Trigger **Rollback** to the `2c26577` deploy directly in the Render dashboard if needed.

---

## 7. Final Competition Compliance Checklist

| ID | Requirement | Day 6 Status |
| --- | --- | --- |
| **M1** | Auth (`POST /api/v1/auth/register`, `login`, `me`), profile (`GET/PUT /api/v1/profile`), `POST /api/eval/token` | **COMPLIANT** (README routes corrected to match implementation) |
| **M2** | Commerce API, exact IDs, Decimal `₹0`-extra-fee pricing, lifecycle simulator | **COMPLIANT** (unchanged; zero regressions) |
| **M3** | Remote Streamable HTTP MCP `/mcp`, 8 mandatory tools (+ 5 helpers), typed schemas, auth & isolation | **COMPLIANT** (unchanged; `13/13` tools preserved) |
| **M4** | Genie AI agent (Gemini + MCP-only writes) | **COMPLIANT** (Day 6 strengthens consent binding; pending push/deploy) |
| **M5** | Code-level guardrails (diet, allergen, closed, budget, `clear_cart`, action-bound consent, `>₹2k` 2-stage, injection) | **COMPLIANT & STRENGTHENED** (`CONSENT_ACTION_MISMATCH` + `CONSENT_AMOUNT_MISMATCH` verified offline) |
| **M6** | End-to-end evals (`>=25` intents, honest metrics, constraint violations, separate MCP/LLM counts, cost rates) | **COMPLIANT & STRENGTHENED** (`evals/reports/day5_resumed_2c26577/` generated; `0` violations; full disclosures) |
| **G1** | Streaming replies & readable tool-call trace | **COMPLIANT** (unchanged) |
| **G2** | Past-order preference memory (enable/disable/clear) | **COMPLIANT** (unchanged) |
| **G3** | Live order tracking pushed into chat / UI | **COMPLIANT** (unchanged) |
| **Bonus** | Voice STT/TTS (`8/8` manual), Hinglish/Hindi, Group ordering, Time/Weather recommendations | **COMPLIANT** (unchanged) |
| **Docs** | PowerShell evaluator guide (`POST /api/eval/token` → `/mcp`), honest version/benchmark disclaimers | **COMPLIANT** |

**Execution note:** Approved for local commit, sanitized `public-main` fast-forward push, hosted CI verification, and 0-Gemini-call production health verification. Historical `40/40` evaluation results remain attributed strictly to commit **`2c26577`**.
