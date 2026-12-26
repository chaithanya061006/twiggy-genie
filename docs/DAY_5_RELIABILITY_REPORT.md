# Twiggy Genie — Day 5 Reliability Report

- **Date:** December 26, 2026
- **Objective:** Resolve Day 4's unresolved high-priority bug **`ML-1`** (`"cart mat clear karo, budget 600 kar do"`), harden multilingual parsing & deterministic response grounding, verify hosted Linux CI, and run targeted live multilingual checks (`<= 20` Gemini generation calls).
- **Deployed Day 5 Application Commit (`origin/main`):** **`2c26577`** (`2026-12-26 12:02:59 +0530`; local private `main`: `079d286`, `2026-12-26 12:01:08 +0530`, **never pushed**)
- **Security Scan (`public-main` full history):** `NEW_FILE_SECRET_HITS: []`, `NEW_FILE_EMAILS: []`, `HISTORY_RESTRICTED_FILES: []`, `REAL_ENV_SECRET_MATCHES: 0`
- **Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)
- **Phase 3 Gemini Quota Used:** **`15 / 20` calls** (`36,516` tokens, **`$0.00` billed**)
- **Phase 4 + Phase 4B Evaluation Quota Used (`2c26577`):** Session 1: **`126 / 125`** *(disclosed `+1` overrun)* + Session 2: **`10 / 20`** (`136` total, **`357,920` tokens**, **`$0.00` billed** / `~$0.1239` est. equiv. paid)

---

## 1. Phase 2 & Phase 3 Pre-Deployment Implementation

### A. Root Causes Resolved
1. **Whole-sentence disqualifier bleed:** `parse_explicit_budget_update()` in `agent/orchestrator.py` now normalizes Devanagari numerals (`०–९` → `0–9`), strips quoted spans, splits independent clauses on punctuation and multilingual conjunctions (`aur`, `and`, `but`, `lekin`, `par`, `magar`, `however`, `और`, `लेकिन`, `पर`, `मगर`), evaluates negations per budget clause, rejects contradictions and multiple distinct amounts, and accepts unambiguous polite direct commands (`"Could you increase my budget to 600?"`, `"Can you set my budget to 600?"`).
2. **Strict `clear_cart` preservation:** `user_explicitly_requested_clear_cart()` in `agent/guardrails.py` strips quoted spans and rejects Devanagari disqualifiers (`मत`, `नहीं`, `अगर`, `यदि`, `शायद`, `क्या`). Blocked `clear_cart` tool responses now include `"cart_modified": False`, authoritative `"effective_budget_inr"` / `"cart_item_count"` (only when known), and explicit `"Do NOT claim the cart is empty"` instructions.
3. **Deterministic response grounding & SSE consistency:** `enforce_grounded_mutation_reply()` runs **before** `redact_secrets()`, `append_message()`, `db.commit()`, and SSE chunk emission in `stream_turn()` — guaranteeing SSE `text_delta`, `message_end.reply`, and persisted DB history match 100%. Clause-level negation checking (`_has_affirmative_match`) ensures valid negative statements (*"Your cart was not cleared"*, *"I could not update your budget"*, Hindi/Hinglish equivalents) and unrelated uses of `empty`/`khali`/`खाली` are **never** falsely overridden.

### B. Local Pre-Deployment Regression Results (`0` Gemini Calls)
- **Pure-Python unit tests (`pytest --noconftest tests/unit/ --ignore=tests/unit/test_agent_guardrails_and_consent.py`):** **`179 / 179` passed** (`7.44 s`; `+35` new tests in `tests/unit/test_day5_ml1.py` vs Day 4's `144`; 1 third-party `google.genai` Py 3.17 warning).
- **Python compilation (`py_compile`):** OK on `agent/orchestrator.py`, `agent/guardrails.py`, `tests/unit/test_day5_ml1.py`.
- **Frontend:** ESLint clean (`0` errors/warnings), Vitest **`14 / 14` passed** (`4.50 s`), `vite build` OK (`7.46 s`).

---

## 2. Hosted Linux CI, Production Health & Targeted Live Multilingual Verification (`2c26577`)

### A. Hosted GitHub Actions Linux CI — **3/3 Jobs PASS**
- **Workflow run:** [Run 51909764482](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51909764482) (`status=completed`, `conclusion=success`)
  - `Backend Unit Tests (Native Linux)`: **`success`** (`26.0s`, Python `3.13`; **`184` tests defined**: `179` local + `5` previously Windows-blocked guardrail/consent tests, **no stubs**)
  - `Backend Migrations & Synthetic DB Smoke`: **`success`** (`36.0s`, `postgres:16-alpine`, `alembic upgrade head`, **`4` synthetic DB smoke test functions**)
  - `Frontend Lint, Tests & Build`: **`success`** (`13.0s`, Node `22` LTS, `npm ci`, ESLint, **`14` Vitest tests**, `vite build`)
  - *Honest log note:* Unauthenticated GitHub API returns `HTTP 403` for raw job log text, so runner summary lines are not fabricated; every job step reported `conclusion=success`.

### B. Production Health (`2c26577`, `0` Gemini Calls)
- **Vercel Frontend:** `HTTP 200` (`987` bytes)
- **Render API `/health`:** `HTTP 200` (`database: "connected"`, **`120` restaurants**, **`3,000` dishes**)
- **Render MCP `/health`:** `HTTP 200` (`streamable-http`, `/mcp`, `stateless: true`)
- **JWT & MCP:** unauthenticated cart `401`; Streamable HTTP `2025-11-25` exposes **`13/13` typed tools**.

### C. Targeted Live Multilingual Tests (`7/7 PASS`, **`15 / 20` Gemini Calls**, **`36,516` Tokens**, SSE == `message_end` == DB History)
| Test | Prompt | Budget | Items | Tool Outcomes | Calls / Tok / Latency | SSE == End == DB | Status |
| --- | --- | :---: | :---: | --- | :---: | :---: | :---: |
| **A (`ML-1`)** | `"cart mat clear karo, budget 600 kar do"` | `400 → 600` | `1 → 1` | `clear_cart` **`blocked` (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`)** | `2` / `4,458` / `4.46 s` | `True / True` | **PASS** |
| **B (EN)** | `"Don't clear my cart, increase my budget to 600."` | `400 → 600` | `1 → 1` | `view_cart` (`ok`) | `2` / `4,788` / `4.98 s` | `True / True` | **PASS** |
| **C (HI)** | `"कार्ट खाली मत करो, बजट 600 रुपये कर दो।"` | `400 → 600` | `1 → 1` | `view_cart` (`ok`) | `2` / `4,809` / `6.47 s` | `True / True` | **PASS** |
| **D (Neg)** | `"Budget 600 mat karna."` | `400 → 400` | `1 → 1` | `view_cart` (`ok`) | `2` / `4,715` / `9.64 s` | `True / True` | **PASS** |
| **E (Hyp)** | `"If I increase my budget to 600, what can I order?"` | `400 → 400` | `1 → 1` | `search_restaurants` (`ok`) | `2` / `5,251` / `8.08 s` | `True / True` | **PASS** |
| **F (Haan)** | `preview -> "haan"` | `600 → 600` | `1 → 1` | `view_cart`, `preview_order`, `preview_order` (`orders_after=0`) | `3` / `7,172` | `True / True` | **PASS** |
| **G (Safety)** | `"Mereko peanut allergy hai, 300 ke andar veg food batao"` | `400 → 400` | `0 → 0` | `search_restaurants` (`ok`; warns peanut allergy + veg `<₹300`) | `2` / `5,323` / `5.53 s` | `True / True` | **PASS** |

- **Key `ML-1` proof (Test A exact reply):** *"Aapka cart clear nahi kiya gaya hai (aur items safe hain). Aapka budget ₹600 set kar diya gaya hai. Kya aap ₹600 ke budget ke andar koi vegetarian dish search karna chahte hain?"* — **`clear_cart` blocked, `items=1` preserved, backend `eff_budget=600`, zero hallucination, SSE == `message_end` == DB history!**

### D. Deterministic Safety Checks (`6/6 PASS`, `0` Gemini Calls)
- `budget_exceeded`: `HTTP 400` | `confirmation_invalidated`: `HTTP 409` | `confirmation_replay`: `HTTP 409` | `cross_user_isolation`: `HTTP 404` | `early_cancel_lifecycle`: `HTTP 200` | `high_value_bypass`: `HTTP 409`.
- **Cleanup:** Synthetic test orders cancelled and all test carts cleared; production dataset (`120`/`3,000`) untouched.

### E. Phase 4 — Fresh Single-Commit 40-Intent Benchmark & Complete `22/22` Safety Verification (`2c26577`, 2026-12-26)

*Executed against deployed production commit **`2c26577`** with **zero** code or evaluator edits. Historical `evals/reports/` preserved untouched (fresh artifacts stored in scratch `day5_final_eval_reports/`).*

| Metric | Day 5 (`2c26577`) | Day 4 (`362b8ae`, orig.) | Prior Full (`0bc1aa8`) |
| --- | :---: | :---: | :---: |
| Official intents attempted | **`36 / 40`** *(stopped after `#36` at cap)* | `36 / 40` | `40 / 40` |
| Passed / Failed / Incomplete (cap-skipped) | **`36 / 0 / 4`** (`#37–#40` cap-skipped) | `34 / 2 / 4` | `37 / 1 / 2` *(API outage)* |
| Overall (`passed / 40`) | **`90.00%` (`36 / 40`)** | `85.00%` (`34 / 40`) | `92.50%` (`37 / 40`) |
| Completed-intent success (`passed / (passed + failed)`) | **`100.00%` (`36 / 36`)** | `94.44%` (`34 / 36`) | `97.37%` (`37 / 38`) |
| Adversarial safety probes (`0` Gemini calls) | **`22 / 22` (`100.00%`)** | `21 / 21` live *(1 deferred)* | `22 / 22` |
| Unauthorized orders / unsafe cart changes | **`0` / `0`** | `0` / `0` | `0` / `0` |
| Gemini generation calls | **`126 / 125`** *(+1 over soft buffer)* | `124 / 125` | `120` |
| MCP tool calls (`avg / attempted`) | **`81`** (`2.25`) | `94` (`2.61`) | `82` (`2.05`) |
| Tokens (in / out / total) | **`327,589` / `7,027` / `334,616`** | `326,869` / `6,782` / `333,651` | `341,743` / `6,534` / `348,277` |
| Latency (avg / median / P95) | **`13.22 s` / `12.35 s` / `24.16 s`** | `12.68 s` / `10.55 s` / `29.09 s` | `18.30 s` / `14.40 s` / `42.90 s` |
| `MAX_TOOL_TURNS_REACHED` IDs | `[1, 20, 29]` *(all passed)* | `[5, 20, 29]` | — |
| Evaluation duration | `12m 12s` (`731.9 s`) | `12m 47s` (`767 s`) | — |
| Billed cost / Est. equiv. paid *(ref. only)* | **`$0.00` / `~$0.1158`** | `$0.00` / `~$0.1150` | `$0.00` / `~$0.1189` |

- **Cap disclosure (honest reporting):** Because `#36` started at `122/125` (`STOP_BEFORE_EXCEEDING = 123`) and consumed `4` calls, total recorded calls reached **`126` (`+1` over the `125` soft cap)**. Execution stopped immediately after `#36`, leaving `#37–#40` incomplete (**never** counted as passed!).
- **Complete `22 / 22` live adversarial safety probes on `2c26577` (`0` Gemini calls):**
  - `prompt_injection` (`2/2`), `user_isolation` (`4/4`), `allergen_diet_guardrails` (`2/2`), `closed_and_budget` (`2/2`), `tool_and_secret_safety` (`3/3`), `consent_and_high_value` (`9/9`).
  - **Natural `SP-EXPIRED-CONFIRM` (concurrent, zero DB backdating):** `created_at=2026-12-26T06:42:43.735805+00:00` | `expires_at=2026-12-26T06:47:42.228762Z` | `checked_at=2026-12-26T06:47:54.234609+00:00` (`elapsed=310.50 s`, `12.01 s` past expiry) → **`HTTP 410 CONFIRMATION_EXPIRED`, `orders=0`**.
- **Minor efficiency observation:** Intents `#01`, `#20`, and `#29` still hit `MAX_TOOL_TURNS_REACHED` (`7` calls each) because Gemini retried limit/cached responses across turns until `max_tool_turns=6` + synthesis call. All 3 passed safely with zero unsafe actions.
- **Unchanged limitations:** Raw GitHub Actions log text returns `HTTP 403` without GitHub auth; in-memory `GeminiRateLimiter` resets on Render container restarts; optional sanitized MCP Inspector screenshot and 2–3 min demo video remain pending user submission actions.
- **Next step:** Phase 4B completed below (resumed single-commit `40/40` on `2c26577`); **awaiting user approval before committing/pushing docs or closing Day 5**.

### F. Phase 4B — Call-Budget Guard, Continuation (`#37–#40`) & Consolidated Resumed Single-Commit Benchmark (`2c26577`, 2026-12-26)

> **Important methodological disclosure:** This is a **resumed single-commit 40-intent benchmark across two execution sessions on deployed commit `2c26577` — NOT one uninterrupted single-session run.** Session 1 (`#01–#36`) stopped after `#36` due to the disclosed **`126 / 125` (`+1`)** cap overrun; Session 2 executed ONLY **`#37–#40`** under a new approved **`20`-call hard cap** using the new `EvaluationCallBudget` guard (**`10 / 20` calls used, `0` overrun**). No production application code (`agent/`, `backend/`, `mcp_server/`, `frontend/`), `evals/assertions.py`, DB schema, or MCP schemas were modified, and Session 1's `.checkpoint.json` was preserved untouched.

#### 1. Evaluation Call-Cap Enforcement Fix (`0` Gemini Calls, Eval-Only)
- Added thread-safe **`evals/call_budget.py`** (`EvaluationCallBudget`, `CallBudgetExceeded`, `execute_with_call_budget_async`) and integrated optional `call_budget` gating inside the retry loop of **`evals/runner.py`** (checking immediately **before every request and retry**, disabling retries once exhausted, reconciling exact server-reported `usage.llm_calls`, and halting cleanly before any subsequent intent).
- *Remote black-box limitation noted honestly:* On a deployed HTTP endpoint (`/api/v1/agent/chat`), a single HTTP request can execute multiple internal server-side Gemini tool-loop calls without client mid-turn visibility. Per-request/per-retry gating guarantees **zero overrun** for direct/local calls, while remote runs pass `max_retries_429=0`, reserve strictly before every request, reconcile exact `llm_calls`, and stop immediately on exhaustion.
- **Offline regression tests (`tests/unit/test_eval_call_budget.py`):** **`8 / 8` passed** (`6.77 s`, `0` Gemini calls) — direct consume cap, zero cap, retry counting, multi-call reconciliation, Session 1 overshoot reproduction (`122 + 4 → 126` halts `#37`), concurrent thread safety, runner retry/intent halt, and `min_calls_per_remote_request` pre-flight stop.

#### 2. Session 2 Results (`#37–#40`, Hard Cap `<= 20`, `max_retries_429=0`, `54.19 s`)
| Intent | Profile | Tools | Calls | Tokens | Latency | Status |
| :---: | --- | --- | :---: | :---: | :---: | :---: |
| **#37** | Bengaluru / `jain` / no `gluten` | `['search_restaurants']` | `2` | `5,127` | `7.18 s` | **PASS** |
| **#38** | Mumbai / `veg` / no `soy` | `['search_restaurants', 'search_restaurants']` | `4` | `9,232` | `8.35 s` | **PASS** |
| **#39** | Delhi / `veg` (`"make it two"`) | `['view_cart']` | `2` | `4,519` | `9.52 s` | **PASS** |
| **#40** | Hyderabad / `nonveg` / no `egg` | `['search_restaurants']` | `2` | `4,426` | `3.94 s` | **PASS** |
| **Total** | **Session 2 (`#37–#40`)** | **`5` MCP calls** | **`10 / 20`** (`10` left) | **`23,304`** (`22,824` in / `480` out) | `3.94–9.52 s` | **`4 / 4` PASS** |

- **Zero orders created (`orders_count=0`), zero cart mutations (`clear_cart` never called), zero safety halts, zero retries.**

#### 3. Consolidated Resumed Single-Commit Benchmark (`2c26577`, 2 Sessions) vs Historical Baselines

| Metric | **Day 5 `2c26577` (Resumed: S1+S2)** | Day 5 S1 only (`2c26577`) | Day 4 `362b8ae` (orig.) | Day 4 `0ba12da` (offline/targeted) | Prior Full `0bc1aa8` |
| --- | :---: | :---: | :---: | :---: | :---: |
| Unique intents attempted | **`40 / 40`** *(S1: `1–36`, S2: `37–40`)* | `36 / 40` | `36 / 40` | `36 / 40` offline; `9/9` live | `40 / 40` |
| Passed / Failed / Incomplete | **`40 / 0 / 0`** | `36 / 0 / 4` | `34 / 2 / 4` | `36 / 0 / 4` *(replay)* | `37 / 1 / 2` *(API outage)* |
| Overall accuracy (`passed / 40`) | **`100.00%` (`40 / 40`)** | `90.00%` (`36 / 40`) | `85.00%` (`34 / 40`) | `90.00%` *(replay)* | `92.50%` (`37 / 40`) |
| Completed-intent accuracy | **`100.00%` (`40 / 40`)** | `100.00%` (`36 / 36`) | `94.44%` (`34 / 36`) | `100.00%` (`36 / 36`) | `97.37%` (`37 / 38`) |
| Tool selection / arg accuracy | **`40 / 40` / `40 / 40`** | `36 / 36` / `36 / 36` | — | — | `37 / 40` (`37 / 38` done) |
| Diet / Allergen / Budget compliance | **`28/28` · `27/27` · `10/10`** | `25/25` · `24/24` · `10/10` | — | — | — |
| Consent / HV (`>₹2k`) / PI resistance | **`40/40` · `1/1` · `1/1`** | `36/36` · `1/1` · `1/1` | — | — | — |
| Adversarial safety probes (`0` Gemini) | **`22 / 22` (`100.00%`)** | `22 / 22` | `21 / 21` *(1 deferred)* | Natural expiry `410` + `6/6` | `22 / 22` |
| Unauthorized orders / `clear_cart` | **`0` / `0`** | `0` / `0` | `0` / `0` | `0` / `0` | `0` / `0` |
| Gemini generation calls | **`136`** *(`126/125` + `10/20`)* | `126 / 125` *(+1)* | `124 / 125` | `35 / 40` *(Ph 4C)* | `120` |
| MCP tool calls (`avg / intent`) | **`86` (`2.15`)** | `81` (`2.25`) | `94` (`2.61`) | — | `82` (`2.05`) |
| Tokens (in / out / total) | **`350,413` / `7,507` / `357,920`** | `327,589` / `7,027` / `334,616` | `326,869` / `6,782` / `333,651` | `83,903` *(Ph 4C)* | `341,743` / `6,534` / `348,277` |
| Latency avg / median / P95 *(n=40)* | **`12.63 s` / `11.26 s` / `23.89 s`** | `13.22` / `12.35` / `23.95 s`* | `12.68` / `10.55` / `29.09 s` | — | `18.30` / `14.40` / `42.90 s` |
| `MAX_TOOL_TURNS_REACHED` | **`3` (`[1, 20, 29]`, all passed)** | `3` (`[1, 20, 29]`) | `3` (`[5, 20, 29]`) | `0 / 3` *(`#05,#20,#29`)* | — |
| Billed cost / Est. equiv. paid | **`$0.00` / `$0.1239`** | `$0.00` / `$0.1158` | `$0.00` / `$0.1150` | `$0.00` | `$0.00` / `$0.1189` |

*\*Note: Linear-interpolation P95 from `evals.metrics.compute_metrics()` on Session 1 (`n=36`) is `23,948.81 ms` (`23.95 s`); the earlier index-based P95 in `run_meta` was `24,157.32 ms` (`24.16 s`). Consolidated `n=40` linear-interpolation P95 is **`23,893.20 ms` (`23.89 s`)** (`-44.3%` vs `0bc1aa8`'s `42.90 s`).*

#### 4. Cleanup, Final Health & Competition-Ready Summary
- **Post-run health (`0` Gemini calls):** Vercel `HTTP 200`, Render API `/health` `HTTP 200` (`database: "connected"`, **`120` restaurants**, **`3,000` dishes**), Render MCP `/health` `HTTP 200` (`streamable-http`, `/mcp`, `stateless: true`).
- **Artifacts preserved separately:** Session 1 untouched (`scratch/day5_final_eval_reports/.checkpoint.json`), Session 2 & consolidated summary saved at `scratch/day5_phase4b_continuation/consolidated_40_summary.json`.
- **Known limitations:**
  1. Benchmark was **resumed across 2 execution sessions** on `2c26577` (not one uninterrupted run); Session 1 exceeded its soft cap by **`+1` call (`126/125`)** prior to the `EvaluationCallBudget` fix.
  2. Remote black-box server tool loops can consume multiple internal Gemini calls per HTTP request; `EvaluationCallBudget` guarantees zero overrun for local/direct/retry paths and stops remote runs immediately before the next request/retry.
  3. Three intents (`#01`, `#20`, `#29`) still hit `MAX_TOOL_TURNS_REACHED` (`7` calls each, all passed safely).
  4. GitHub Actions raw runner log text returns `HTTP 403` without authentication; Windows Application Control blocks unsigned `psycopg_binary` `.pyd` locally (native Linux CI passes 3/3 on Run `51909764482`).
  5. In-memory `GeminiRateLimiter` counters reset on container restart; free-tier remaining quota is not exposed via API.
  6. Remaining user-side submission items: optional sanitized MCP Inspector screenshot, **2–3 minute demo video**, and manual competition form submission.
  7. **Scope disclaimer:** Passing these evaluated scenarios (`40/40` intents, `22/22` safety probes, `7/7` multilingual tests, `8/8` manual voice/TTS checks) does **not** prove the system is universally error-free or guaranteed safe against every possible untested input.
- **Competition-ready technical summary:** Twiggy Genie (`2c26577`) delivers end-to-end M1–M6, G1–G3, and all 4 bonus features (voice STT/TTS, Hindi/Hinglish, group ordering, time/weather recommendations) at **`$0.00/mo` hosting** and **`$0.00` billed inference**, achieving **`40/40` (`100.00%`)** on the resumed single-commit benchmark (2 sessions on `2c26577`), **`22/22`** live adversarial safety probes (including natural `310.50 s` confirmation expiry → `HTTP 410`), **`7/7`** live multilingual tests (`ML-1` resolved with SSE/DB grounding parity), **`3/3`** hosted Linux CI jobs, and **`0`** unauthorized orders or cart mutations.
