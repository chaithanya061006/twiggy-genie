# Twiggy Genie — Day 5 Reliability Report

- **Date:** December 26, 2026
- **Objective:** Resolve Day 4's unresolved high-priority bug **`ML-1`** (`"cart mat clear karo, budget 600 kar do"`), harden multilingual parsing & deterministic response grounding, verify hosted Linux CI, and run targeted live multilingual checks (`<= 20` Gemini generation calls).
- **Previous Baseline:** App commit `0ba12da`, remote HEAD `285b29d`, local private `main` `cf3bb63`.
- **Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)

---

## 1. Phase 2 & Phase 3 Pre-Deployment Implementation

### A. Root Causes Resolved
1. **Whole-sentence disqualifier bleed:** `parse_explicit_budget_update()` in `agent/orchestrator.py` now normalizes Devanagari numerals (`०–९` → `0–9`), strips quoted spans, splits independent clauses on punctuation and multilingual conjunctions (`aur`, `and`, `but`, `lekin`, `par`, `magar`, `however`, `और`, `लेकिन`, `पर`, `मगर`), evaluates negations per budget clause, rejects contradictions and multiple distinct amounts, and accepts unambiguous polite direct commands (`"Could you increase my budget to 600?"`, `"Can you set my budget to 600?"`).
2. **Strict `clear_cart` preservation:** `user_explicitly_requested_clear_cart()` in `agent/guardrails.py` strips quoted spans and rejects Devanagari disqualifiers (`मत`, `नहीं`, `अगर`, `यदि`, `शायद`, `क्या`). Blocked `clear_cart` tool responses now include `"cart_modified": False`, authoritative `"effective_budget_inr"` / `"cart_item_count"` (only when known), and explicit `"Do NOT claim the cart is empty"` instructions.
3. **Deterministic response grounding & SSE consistency:** `enforce_grounded_mutation_reply()` runs **before** `redact_secrets()`, `append_message()`, `db.commit()`, and SSE chunk emission in `stream_turn()` — guaranteeing SSE `text_delta`, `message_end.reply`, and persisted DB history match 100%. Clause-level negation checking (`_has_affirmative_match`) ensures valid negative statements (*"Your cart was not cleared"*, *"I could not update your budget"*, Hindi/Hinglish equivalents) and unrelated uses of `empty`/`khali`/`खाली` are **never** falsely overridden.

### B. Local Pre-Deployment Regression Results (`0` Gemini Calls)
*(Filled in after local test run below.)*

---

## 2. Deployment, Hosted Linux CI & Targeted Live Verification
*(Updated after push, CI verification, and capped `<= 20`-call live multilingual suite.)*
