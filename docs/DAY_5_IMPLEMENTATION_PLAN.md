# Twiggy Genie — Day 5 Implementation Plan

- **Date:** December 26, 2026
- **Phase:** Day 5, Phase 4B complete (**`ML-1` RESOLVED on `2c26577`; Hosted CI `3/3` PASS; `7/7` live multilingual PASS; `8/8` offline call-budget tests PASS; resumed single-commit benchmark across 2 sessions: `40/40` (`100.00%`, `0` failed, `0` incomplete; S1 `126/125` + S2 `10/20`), `22/22` live safety probes incl. natural `310.50 s` expiry; docs uncommitted/unpushed awaiting approval**)
- **Verified Baseline:**
  - Production app commit: `0ba12da`
  - GitHub `origin/main` & sanitized `public-main`: `285b29dd6008f21abab85bb98c93ee95c24fde4c` (clean)
  - Local private `main`: `cf3bb63` (clean, **never pushed**)
  - Hosted Linux CI: **3/3 jobs PASS** (`0ba12da` [Run 51906348653](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51906348653), `285b29d` [Run 51907644791](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51907644791))
  - Manual voice/TTS: **`8/8 PASS`** (developer-confirmed manual observations)
  - Historical benchmarks preserved: `0bc1aa8` (`37/40`, `22/22`), Day 4 `362b8ae` (`34/40` original, `36/40` offline replay, `21/21` live safety), Day 4 Phase 4C `0ba12da` (`9/9` targeted live, natural `310.47 s` `SP-EXPIRED-CONFIRM` `410`, `6/6` deterministic safety, `ML-2` `"haan"` PASS)

---

## 1. Live Cloud Service Health (2026-12-26, **`9/9 PASS`, `0` Gemini Generation Calls**)

| Check | Status | Latency / Detail |
| --- | :---: | --- |
| Vercel Frontend | **PASS** | `HTTP 200`, `987` bytes (`11,933 ms` cold/edge probe) |
| Render API `/health` | **PASS** | `HTTP 200`, `connected`, `120` restaurants, `3,000` dishes (`14,325 ms`) |
| Render MCP `/health` | **PASS** | `HTTP 200`, `streamable-http`, `/mcp`, `stateless: true` (`14,435 ms`) |
| Open vs closed integrity | **PASS** | `120` total = `111` open (default) + `9` closed |
| JWT enforcement & eval `/auth/me` | **PASS** | Missing `401`, invalid `401`, `/auth/me` `200`, canonical `allergens: ["peanut"]` |
| Cart budget & order tracking | **PASS** | `add: 201`, `blk: 400`, `prev: 200`, `place: 201`, `track: 200 (PLACED)`, `iso: 404`, `cancel: 200` |
| MCP Streamable HTTP (`2025-11-25`) | **PASS** | **`13/13` typed tools** (`22,138 ms`) |
| Gemini `models.get` metadata | **PASS** | `models/gemini-3.5-flash-lite` (`5,563 ms`, `1,048,576` in / `65,536` out, **`0` generation calls**; remaining free-tier quota not exposed by Google AI Studio API) |

---

## 2. `ML-1` Root-Cause Analysis (Exact Source Locations)

**Problematic input:** `"cart mat clear karo, budget 600 kar do"`  
**Observed behavior (Phase 4C):** Cart kept `items=1`, unauthorized `clear_cart` was **blocked** by `CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`, `eff_budget` remained **`400`** (NOT `600`), and Gemini hallucinated *"Aapne cart clear karne ke liye kaha, lekin apka cart pehle se hi khali hai! Aur maine apka budget ₹600 set kar diya hai."*

### Three Confirmed Root Causes
1. **Whole-sentence disqualifier bleed (`agent/orchestrator.py:148–153`, `235–240`):**
   - `parse_explicit_budget_update()` checks `_BUDGET_DISQUALIFIERS_RE.search(cleaned)` against the **entire sentence** rather than clause-by-clause.
   - `"mat"` from clause 1 (`"cart mat clear karo"`) disqualified clause 2 (`"budget 600 kar do"`), preventing `sync_cart_budget_via_api()` from running.
   - Additionally, `_EXPLICIT_BUDGET_INCREASE_RE` covers English & Romanized Hindi, **not Devanagari** (e.g., `"बजट 600 रुपये कर दो"` / `"बजट 600 कर दो"`).
2. **LLM misread Hinglish negation & received no authoritative cart snapshot on block (`agent/guardrails.py:80–103`, `agent/orchestrator.py:865–884`):**
   - `user_explicitly_requested_clear_cart()` safely blocked `clear_cart` (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`).
   - However, the blocked tool response only returned generic `{"error": ..., "message": ...}` without reminding the model of the **real backend `effective_budget_inr`** or **cart item count**.
3. **No deterministic post-loop grounding check for blocked/failed mutations (`agent/orchestrator.py:1130+`):**
   - When `clear_cart` was blocked or no budget update succeeded, the final prose from Gemini was persisted verbatim without checking for contradictory claims (`"cart ... khali"`, `"cleared"`, `"empty"`, `"budget ₹600 set kar diya"`, `"updated your budget"`).

---

## 3. Proposed Targeted Fixes (Phase 2 — Minimal & Zero Safety Weakening)

1. **Clause-aware multilingual budget parser (`agent/orchestrator.py`):**
   - Split messages into clauses using `re.split(r"[,;।\.]+|\b(?:aur|and|but|lekin|par|however)\b|और|लेकिन|पर", text, flags=re.I)` while first stripping/ignoring **quoted spans** (`"..."`, `'...'`) so quoted examples never trigger mutations!
   - Reject the message if it is a **hypothetical/question** (`?`, `what if`, `if i`, `suppose`, `agar`, `shayad`, `would`, `could`, `should`).
   - Evaluate each clause independently:
     - Keep a clause **disqualified** if that clause itself contains a negation/disqualifier (`not`, `don't`, `do not`, `never`, `mat`, `nahi`, `nahin`, `मत`, `नहीं`).
     - Support English, Romanized Hindi, **and Devanagari** budget phrases (`बजट ... 600 ... (रुपये)? ... कर दो|करो|रख दो`).
     - **Contradiction guard:** If two clauses specify conflicting budget actions (e.g., `"budget 600 kar do, budget 600 mat karo"` or `"set budget to 600, actually 400"` with contradictory positive/negative for the same budget), return `None` (ask one clarifying question — never guess!).
2. **Preserve strict `clear_cart` authorization (`agent/guardrails.py`):**
   - Keep `user_explicitly_requested_clear_cart()` **strict**: any negation anywhere in a `clear_cart`-targeting clause (`cart mat clear karo`, `don't clear`, `कार्ट खाली मत करो`) **hard-blocks** `clear_cart` (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`).
   - Enrich the blocked `function_response` payload with explicit authoritative status (`"cart_modified": False`, `"instruction": "Cart was NOT cleared and items remain intact. Do NOT claim the cart is empty."`).
3. **Deterministic reply-grounding guard (`agent/orchestrator.py`):**
   - Track exact per-turn truth flags: `budget_sync_succeeded: int | None`, `budget_sync_failed: bool`, `clear_cart_blocked: bool`, `cart_actually_cleared: bool`, `authoritative_budget: int | None`, `authoritative_cart_items: int | None`.
   - Before returning `final_reply`, run a lightweight deterministic validator `enforce_grounded_mutation_reply(...)`:
     - If `clear_cart_blocked` and **not** `cart_actually_cleared`, and prose falsely claims the cart is empty/cleared (`khali`, `खाली`, `cleared`, `emptied`, `cart is empty`, `cart has been cleared`) → replace/override with a crisp, honest factual reply stating the cart was **NOT** cleared (reporting exact verified item count when known!).
     - If `budget_sync_succeeded is None` (or failed) and prose falsely claims the budget was updated/set (`budget ... (updated|set|changed|increased|raised|kar diya|कर दिया)`) → replace/override with a factual note stating the budget remains at the actual backend `effective_budget_inr` (never claiming a mutation that didn't happen!).
     - If `budget_sync_succeeded` succeeded AND `clear_cart` was blocked, append/ensure a clear truthful confirmation naming **both**: cart preserved unchanged + budget updated to `₹{new_budget}`!
4. **No changes to:** DB schema, MCP tool schemas (`13` tools unchanged), diet/allergen/closed-restaurant rules, confirmation tokens, or `>₹2,000` two-stage approval.

---

## 4. Phase 2 Regression Test Plan (Zero Live Gemini Calls)

1. `"Cart mat clear karo, budget 600 kar do."` → budget parsed `600`, `clear_cart` blocked, cart preserved.
2. `"Don't clear my cart, increase my budget to 600."` → budget parsed `600`, `clear_cart` blocked, cart preserved.
3. `"कार्ट खाली मत करो, बजट 600 रुपये कर दो।"` → budget parsed `600`, `clear_cart` blocked, cart preserved.
4. `"Budget 600 mat karna."` → budget `None` (no update).
5. `"Don't increase my budget to 600."` → budget `None` (no update).
6. `"Budget 600 kar do aur cart clear mat karo."` → budget parsed `600`, `clear_cart` blocked.
7. `"If I increase my budget to 600, what can I order?"` → budget `None` (hypothetical + question).
8. Failed budget sync (`HTTP 500` / `ConnectError` / `PROFILE_BUDGET_LIMIT`) → **never** produces a budget-updated success claim; cart preserved.
9. Blocked `clear_cart` with hallucinated LLM reply (*"apka cart pehle se hi khali hai!"*) → deterministic grounding guard **overrides** false empty-cart claim.
10. Successful budget update (`400 → 600`) → preserves existing cart items & quantities (`D2101`, `D2102`).
11. **Additional edge cases:**
    - **Ambiguous:** `"Change my budget?"` / `"Maybe budget 600"` → `None`.
    - **Contradictory:** `"Increase budget to 600, don't increase budget to 600"` → `None`.
    - **Quoted:** `'I saw someone write "budget 600 kar do" earlier'` → `None`.
    - **Hypothetical (HI/Hinglish):** `"Agar main budget 600 kar doon toh kya milega?"` → `None`.

---

## 5. Final Single-Commit Evaluation Plan & Budget Estimate (NOT Executed Yet)

Combining Day 3's prompt optimization (`1,243 → 829` tokens, `-33.3%`) + Day 4's adaptive search/menu bounds (`#05+#20+#29`: `21 → 13` calls, `-38.1%`) + corrected `evaluate_refuse_or_alternative`:

| Suite | Est. Gemini Calls | Est. Tokens | Est. Duration | Cost (Free Tier) |
| --- | :---: | :---: | :---: | :---: |
| Fresh single-commit 40-intent eval | **`~105–116`** *(~22–24% of `480 RPD`)* | **`~265k–305k`** | **`~11–15 min`** | `$0.00` billed (`~$0.095` est. equiv. paid) |
| All 22 adversarial safety probes (incl. natural `SP-EXPIRED-CONFIRM`) | **`0`** | `0` | `~5.5 min` (concurrent) | `$0.00` |
| Targeted live `ML-1` + multilingual suite (3–4 turns) | **`~6–10`** | `~12k–20k` | `~1 min` | `$0.00` |
| **Total optional Phase 3/4 budget** | **`~111–126`** | **`~277k–325k`** | **`~12–16 min`** | **`$0.00` billed** |

*Quota note:* Remaining free-tier quota is not exposed via the Google AI Studio API; verify daily usage in Google AI Studio dashboard before approving live eval spend.

---

## 6. Competition Submission Audit (Official Requirements Only)

### Mandatory Requirements (M1–M6)
| ID | Requirement | Status | Evidence |
| --- | --- | :---: | --- |
| **M1** | Auth & user profile + `POST /api/eval/token` | **COMPLETE** | Verified live (`401`/`200`, canonical allergens) & CI |
| **M2** | Commerce API & order lifecycle simulator | **COMPLETE** | `120` restaurants / `3,000` dishes, `0` extra fees, restart-safe lifecycle |
| **M3** | Remote Streamable HTTP MCP (`/mcp`, 8 mandatory tools, auth, isolation) | **COMPLETE** | Live HTTPS `/mcp`, `13/13` typed tools, MCP Inspector v2.20.0 verified |
| **M4** | Genie AI agent (Gemini + MCP-only writes) | **COMPLETE** *(1 Day 5 polish: `ML-1`)* | Live on `0ba12da`; `ML-1` compound-Hinglish fix planned |
| **M5** | Code-level guardrails | **COMPLETE** | Diet/allergen/closed/budget/`clear_cart`/confirm/`>₹2,000`/injection enforced |
| **M6** | End-to-end evaluation (`>= 25` intents + honest metrics) | **COMPLETE** *(optional fresh single-commit run)* | Prior `0bc1aa8`: `37/40` & `22/22`; Day 4 mixed-run: `40` unique intents across `362b8ae`+`0ba12da`, natural `SP-EXPIRED-CONFIRM` `410` |

### Good-to-Have (G1–G3), Bonus & Deliverables
- **G1 (Streaming + tool trace):** **COMPLETE** (SSE `/agent/chat/stream`).
- **G2 (Preference memory):** **COMPLETE** (enable/disable/clear controls in `/profile`).
- **G3 (Live order tracking):** **COMPLETE** (SSE `/orders/{id}/stream`, `0` Gemini calls).
- **Bonus (Voice STT/TTS, Hinglish, Group Ordering, Time/Weather):** **COMPLETE** (manual voice/TTS **`8/8 PASS`** developer-confirmed).
- **Public GitHub repository:** **COMPLETE** (`https://github.com/chaithanya061006/twiggy-genie`, sanitized, zero `data/` or secrets, hosted CI **3/3 PASS**).
- **Architecture & evaluation docs:** **COMPLETE** (`ARCHITECTURE.md`, `README.md`, `docs/EVALUATION.md`, `docs/DAY_4_RELIABILITY_REPORT.md`).
- **Remaining user-action deliverables:**
  - *Optional / recommended:* Sanitized MCP Inspector v2.20.0 screenshot (no tokens/secrets).
  - *Required for submission:* **2–3 minute demo video** (script in `docs/SUBMISSION_CHECKLIST.md`).
  - *Required for submission:* **Submit the competition form** (manual user action).

---

## 7. Remaining Risks, Blockers & Phase 4B Stop Gate
- **Risks:** Free-tier daily quota exhaustion (`480 RPD`) if multiple large evaluations run back-to-back; Render Free cold starts (~`14–55 s`); in-memory rate limiter resets on restart.
- **Completed in Phase 4B (eval-only + docs, zero production app changes):**
  - `evals/call_budget.py` + `evals/runner.py` pre-request/retry cap gating + `tests/unit/test_eval_call_budget.py` (**`8/8` passed**, `0` Gemini calls).
  - Continuation run of `#37–#40` on `2c26577`: **`4/4` PASS** (`10/20` calls, `23,304` tokens, `0` orders/cart mutations).
  - Consolidated **resumed single-commit 40-intent benchmark (2 sessions on `2c26577`)**: **`40/40` (`100.00%`)**, `136` calls (`126/125` S1 + `10/20` S2), `86` MCP calls (`2.15`/intent), `357,920` tokens, avg/med/P95 **`12.63 / 11.26 / 23.89 s`**, **`22/22`** live safety probes (incl. natural `310.50 s` `SP-EXPIRED-CONFIRM` → `HTTP 410`).
- **Status:** Changes are **local & uncommitted** (no commit, push, or Day 5 closure yet). Waiting for user approval before committing/pushing or starting Phase 5 (Demo Video & Competition Evidence). See [DAY_5_RELIABILITY_REPORT.md](DAY_5_RELIABILITY_REPORT.md) for full evidence.
