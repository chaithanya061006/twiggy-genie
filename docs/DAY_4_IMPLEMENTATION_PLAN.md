# Twiggy Genie — Day 4 Implementation Plan

- **Date:** December 26, 2026
- **Phase:** Day 4 **CLOSED** (`0ba12da` live & CI-verified; final Day 4 docs published; **Day 5 priority bug `ML-1` logged — do NOT begin Day 5 automatically**)
- **Last Confirmed Baseline:**
  - GitHub `origin/main`: `fc28708` (CI & docs) / `362b8ae` (production app code)
  - Local private `main`: `22464a8` (clean, **never pushed**)
  - Sanitized `public-main`: `fc28708` (clean)
- **Live Services:** Vercel Frontend + Render API + Render Streamable HTTP MCP + Neon PostgreSQL (`120` restaurants, `3,000` dishes)
- **Model:** `gemini-3.5-flash-lite` (Google AI Studio free tier; paid billing **NOT** enabled)

---

## 1. Current System Health (2026-12-26, **`9/9` Live Checks Passed, `0` Gemini Generation Calls**)

| Group | Check | Status | Latency / Detail |
| --- | --- | :---: | --- |
| Deploy | Vercel Frontend | **PASS** | `HTTP 200`, `987` bytes (`1,221 ms`) |
| Deploy | Render API `/health` | **PASS** | `HTTP 200`, `status: "ok"` (`54,398 ms` cold start) |
| Database | Neon connectivity & counts | **PASS** | `connected`, `120` restaurants, `3,000` dishes |
| Deploy | Render MCP `/health` | **PASS** | `HTTP 200`, `streamable-http`, `/mcp`, `stateless: true` (`24,858 ms` cold start) |
| Database | Open vs closed restaurant integrity | **PASS** | `120` total = `111` open (default) + `9` closed |
| Auth | JWT enforcement & eval `/auth/me` | **PASS** | Missing `401`, invalid `401`, `/auth/me` `200`, canonical `allergens: ["peanut"]` |
| Commerce | Cart budget & order tracking cycle | **PASS** | `add: 201`, `blk: 400`, `prev: 200`, `place: 201`, `track: 200 (PLACED)`, `iso: 404`, `cancel: 200` |
| MCP | Streamable HTTP (`2025-11-25`) | **PASS** | **`13/13` typed tools** (`4,320 ms`) |
| Gemini | `models.get` metadata probe | **PASS** | `models/gemini-3.5-flash-lite`, `1,048,576` in / `65,536` out (`684 ms`, **`0` generation calls**) |

*Quota note:* Remaining free-tier quota count is not exposed via the Google AI Studio API.

---

## 2. Existing Capabilities & Competition Audit Summary

### Mandatory Requirements (M1–M6) & Good-to-Have Goals (G1–G3) — ALL Implemented
- **M1 (Auth & profile):** Signup, login, Argon2id, JWT, `POST /api/eval/token`, `veg`/`jain`/`eggetarian`/`nonveg`, allergens, budget, isolation.
- **M2 (Commerce API & lifecycle):** 120 restaurants, 3,000 dishes, exact IDs, Decimal pricing (`₹0` extra fees), restart-safe `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED / CANCELLED`.
- **M3 (Remote Streamable HTTP MCP):** `/mcp` live on Render (`protocolVersion: "2025-11-25"`), **`13/13` typed tools** (`8` mandatory + `5` optional helpers), verified both by official Python MCP SDK and manually via **MCP Inspector v2.20.0**.
- **M4 (Genie agent):** `google-genai` (`gemini-3.5-flash-lite`) routing all writes through `/mcp`, Day 3 `D3-01` dynamic `PORT` sync + `D3-04` prompt optimization (`1,243 → 829` tokens).
- **M5 (Code-level guardrails):** Diet/allergen/closed-restaurant/budget hard blocks, SHA-256 single-use expiring confirmations, two-stage `>₹2,000` approval, prompt-injection framing, runtime `clear_cart` explicit-consent block (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`).
- **M6 (Evaluations):** Existing 40-intent harness (`evals/`), last full live benchmark at `0bc1aa8`: **`37/40` (`92.50%`)** overall, **`37/38` (`97.37%`)** completed, **`22/22`** safety probes (`0` unsafe orders).
- **G1–G3:** SSE streaming + `Activity` tool trace (`G1`), past-order preference memory with enable/disable/clear controls (`G2`), live order tracking SSE (`G3`).

### Bonus Features — ALL Implemented
- **Voice STT/TTS:** `frontend/src/hooks/useVoiceInput.js`, `frontend/src/utils/speech.js`, `frontend/src/pages/GenieChatPage.jsx`.
- **Hinglish / Hindi:** `agent/prompts.py`, `agent/consent.py`, `agent/guardrails.py`.
- **Group ordering:** `/groups`, `/groups/join`, `/groups/:groupId` with hashed invite links & SSE cart sync.
- **Time-of-day & weather recommendations:** 5 meal windows + Open-Meteo / `wttr.in` live fallback.

---

## 3. Identified Real Gaps (Prioritized — No Unnecessary Rebuilds)

| Priority | ID | Gap | Why It Matters |
| :---: | --- | --- | --- |
| **P0** | `D4-01` | **No Linux CI workflow (`.github/workflows/`)** | Native local pytest for `tests/unit/test_agent_guardrails_and_consent.py` and DB-backed tests is blocked on Windows by Application Control (`NotSigned` `psycopg_binary` `.pyd`). Linux CI natively proves all **136** unit tests + migrations + synthetic DB smoke tests + frontend build on every push without touching OS security or exposing Neon creds/restricted datasets. |
| **P1** | `D4-02` | **No synthetic-fixture DB integration smoke test for public CI** | Existing `tests/integration/*.py` and `tests/security/*.py` hardcode exact official dataset counts/IDs (`120`, `3,000`, `R001`, `R013`, `D0001` ₹343, `D0003`/`D0004`, `430` zero-spice). Public CI must **not** upload restricted `data/`, so a small synthetic-fixture suite (`S001`/`SD001`) is needed to verify Alembic + real Postgres end-to-end. |
| **P1** | `D4-03` | **Evaluation benchmark predates Day 2 & Day 3 fixes (`0bc1aa8` → `362b8ae`)** | Current live app has Day 2 budget enforcement + rate limiter and Day 3 dynamic `PORT` sync, `clear_cart` guardrail, and **`-33.3%`** prompt tokens (`1,243 → 829`). Updating M6 results (with explicit user approval for quota spend) gives fresh, stronger submission evidence. |
| **P2** | `D4-04` | **Manual voice/Hinglish real-audio verification & final submission artifacts** | Voice STT/TTS code is already complete, but headless automation cannot capture real microphone audio or confirm audible speaker playback on Chrome/Edge (`en-IN`, `hi-IN`, mixed Hinglish). Also missing: sanitized MCP Inspector screenshot & recorded 2–3 min demo video. |
| **P2** | `D4-05` | **Optional polish: doc consistency refresh (`SUBMISSION_CHECKLIST.md`)** | `docs/SUBMISSION_CHECKLIST.md` still cites Day 1/Phase 9 counts (`87/87` unit tests, `0bc1aa8`) rather than referencing the latest Day 3 `131+5` tests, `362b8ae` app commit, and MCP Inspector v2.20.0 evidence. |

---

## 4. Proposed GitHub Actions Ubuntu CI Workflow (`D4-01` & `D4-02`)

File to create (in **Phase 2**, after approval): **`.github/workflows/ci.yml`**  
Triggers: `push` to `main`, `pull_request`, and `workflow_dispatch`.  
Security rules: **zero Neon credentials, zero Gemini API key, zero restricted `data/` files, read-only `permissions: contents: read`.**

### Job 1: `backend-unit` (`ubuntu-latest`, Python `3.13` matching production `Dockerfile`)
- Checkout + `actions/setup-python@v5` (pip cache)
- `pip install -r requirements.txt`
- Env (dummy CI-only values — never real secrets):
  - `APP_ENV=test`
  - `DATABASE_URL=postgresql://ci:ci@127.0.0.1:5432/twiggy_ci`
  - `JWT_SECRET_KEY=ci-only-dummy-secret-key-at-least-32-chars-long`
  - `GEMINI_API_KEY=` *(empty; unit tests mock Gemini)*
- Command: **`pytest --noconftest tests/unit/ -v`**  
  → Runs **ALL 8 unit test files including `test_agent_guardrails_and_consent.py` natively on Linux** (**136/136 tests**, zero stubs, zero App Control block!).

### Job 2: `backend-db-synthetic` (`ubuntu-latest`, Python `3.13`, **`postgres:16` service container**)
- Isolated ephemeral PostgreSQL (`twiggy_ci` / `ci` / `ci`, health-checked via `pg_isready`)
- `alembic upgrade head && alembic current`
- Verify clean roundtrip rollback/upgrade on disposable DB (`alembic downgrade 64ee8ceed285 && alembic upgrade head` — optional)
- Run new **`tests/ci/test_synthetic_db_smoke.py`** (uses **only synthetic test records** `S001`, `SD001`, `SD002`, zero restricted `data/`):
  - Signup, login, Argon2 password hashing, JWT rejection (`401`)
  - `POST /api/eval/token` + `GET /api/v1/auth/me` (`.local` email!)
  - Diet/allergen/closed-restaurant hard blocks
  - Cart budget enforcement (`BUDGET_EXCEEDED`), explicit `PUT /api/v1/cart/budget`, `PROFILE_BUDGET_LIMIT`, confirmation invalidation (`409`), replay protection (`409`), high-value `>₹2,000` two-stage approval, cross-user isolation (`404`), early cancellation (`200`)
  - All `13/13` MCP tool schemas discoverable via `create_mcp_server().list_tools()`

### Job 3: `frontend` (`ubuntu-latest`, Node `22` LTS — required by `vitest 5.1.2`)
- `working-directory: frontend`
- `npm ci`
- `npm run lint`
- `npm test`
- `npm run build`

*Note on existing `tests/integration/*.py` & `tests/security/*.py`:* Remain untouched for authorized local Linux/WSL2 runs where the official `data/` directory is supplied privately.

---

## 5. Voice & Multilingual Audit & Plan

### Already Implemented (Verified in Source — Zero Rebuild Required)
- **STT (`frontend/src/hooks/useVoiceInput.js`):** Browser `SpeechRecognition`/`webkitSpeechRecognition`, `en-IN` and `hi-IN`, interim transcript, editable text before send, start/stop/cancel, permission-on-click, zero raw audio recording/upload, browser speech-service privacy disclosure, error messages (`not-allowed`, `no-speech`, `audio-capture`, `network`), text fallback.
- **TTS (`frontend/src/utils/speech.js` + `GenieChatPage.jsx`):** `SpeechSynthesis`, speaker button, `autoRead` toggle (**OFF by default**), play/pause/resume/stop, `pickPreferredVoice()` for `en-IN`/`hi-IN`, `detectSpeechLang()` for Devanagari, `stripForSpeech()` removing markdown/JSON/UUIDs/URLs/converting `₹` → `"rupees"`.
- **Hinglish/Hindi (`agent/prompts.py`, `agent/consent.py`, `agent/guardrails.py`):** Multilingual intent handling, ID preservation, casual acknowledgement rejection (`haan`, `theek hai`, `accha`), explicit `clear_cart` Hinglish/Devanagari blocking (`cart mat clear karo`).

### Known Limitations & Honest Verification Plan
- **Browser compatibility:** `SpeechRecognition` works best in Chrome/Edge; Firefox/Safari fall back cleanly to text input. Mixed-language Hinglish transcription accuracy depends on the browser provider's speech engine.
- **No automated mic/audio proof:** Provide a short manual Chrome/Edge checklist for the user (3 English/Hindi/Hinglish voice prompts + audible TTS playback check) — **never** claim real-audio testing based solely on mocked tests.
- **No code changes needed in Phase 2** unless manual testing uncovers a real bug.

---

## 6. Competition Evaluation Strategy & Gemini API Usage Estimate (`D4-03`)

### Official Requirements vs Optional Enhancements
- **Highest priority (scoring + reliability):** Keep M1–M6 & G1–G3 rock solid, add native Linux CI (`D4-01`/`D4-02`), refresh `SUBMISSION_CHECKLIST.md` (`D4-05`), and optionally re-run the official 40-intent M6 eval on `362b8ae` once approved.
- **Lower priority (optional polish):** Manual voice audio checklist, sanitized MCP Inspector screenshot, 2–3 minute demo video recording.

### Estimated Gemini Quota for Full 40-Intent Evaluation (Requires Explicit Approval!)
Based on the last verified live run (`0bc1aa8`: `120` calls, `341,743` in / `6,534` out = `348,277` total tokens) adjusted for Day 3's **`-414` tokens/call** `D3-04` prompt optimization:

| Metric | Prior Run (`0bc1aa8`) | Estimated on `362b8ae` | Free-Tier Cap / Cost |
| --- | :---: | :---: | --- |
| Gemini generation calls | `120` (`3.00`/intent) | **`~115–125`** | `480 RPD` (~25% of daily cap) |
| Input tokens | `341,743` | **`~292,000`** (`-49,680` est.) | `250k TPM` (safe at `12 RPM`) |
| Output tokens | `6,534` | **`~6,500`** | — |
| Total tokens | `348,277` | **`~298,500`** (`~-14.3%`) | — |
| Estimated wall-clock time | `~12–15 min` | **`~12–18 min`** (with `12 RPM` guard + `2 s` pacing) | — |
| Actual billed inference cost | `$0.00` | **`$0.00`** | Google AI Studio free tier |
| Est. equiv. paid cost (reference only) | `~$0.1189` | **`~$0.104`** | Reference estimate only (not billed) |

*Safety rule:* Do **NOT** execute the 40-intent eval until explicitly approved by the user. Note that because `data/intents.json` is restricted and exists only locally, the eval harness runs locally against Render + Neon (never inside public GitHub Actions).

---

## 7. Proposed Day 4 Phase 2 Tasks & Acceptance Criteria

1. **Create `.github/workflows/ci.yml`** (`D4-01`) — 3 jobs (`backend-unit`, `backend-db-synthetic`, `frontend`), read-only permissions, zero real secrets, zero `data/`.
2. **Create `tests/ci/test_synthetic_db_smoke.py`** (`D4-02`) — Self-contained synthetic Postgres fixtures (`S001`, `SD001`, `SD002`) verifying auth, eval token, diet/allergen/closed blocks, budget/invalidation/replay/HV/isolation/lifecycle, and `13/13` MCP tool schemas.
3. **Refresh `docs/SUBMISSION_CHECKLIST.md`** (`D4-05`) — Align counts/commit refs with Day 2 (MCP Inspector v2.20.0) & Day 3 (`362b8ae`, `131+5` tests, `-33.3%` prompt tokens, `-66.7%` Turn 4 calls).
4. **Acceptance criteria:**
   - Local `pytest --noconftest tests/unit/` (`131/131`), frontend lint/test/build (`14/14`), and YAML syntax validation pass.
   - Zero application code/DB schema/MCP tool regressions.
   - Zero secrets/restricted datasets in diff or `public-main` history.
   - After approved push to GitHub, **all 3 GitHub Actions jobs turn green on Ubuntu Linux** — natively executing `test_agent_guardrails_and_consent.py` with zero stubs!
## 8. Phase 2 Completed Deliverables & Stop Gate (2026-12-26)
- **Created:** `.github/workflows/ci.yml` (`backend-unit`, `backend-db-synthetic`, `frontend`; read-only `permissions: contents: read`, `postgres:16-alpine` ephemeral DB, zero real secrets, zero restricted `data/`).
- **Created:** `tests/ci/test_synthetic_db_smoke.py` (self-contained `S001`/`S002` + `SD001`–`SD005` fixtures covering JWT auth, `.local` eval token, veg/allergen/closed blocks, budget/cart preservation, `PROFILE_BUDGET_LIMIT`, confirmation invalidation, replay prevention, `>₹2,000` two-stage approval, cross-user isolation, lifecycle/cancel, and all `13/13` MCP tool schemas).
- **Updated:** `docs/SUBMISSION_CHECKLIST.md` (Day 2 MCP Inspector v2.20.0 evidence, Day 3 `362b8ae` & `5d71a40`, `131` native + `5` stub-based tests, `-33.3%` prompt tokens, `-66.7%` budget-increase calls, `0bc1aa8` `37/40` & `22/22` benchmark, voice/multilingual status, and explicit **pending** flags for hosted CI and real-mic/audible-TTS verification).
- **Unchanged:** Zero application code, DB schema, MCP tool, or environment changes. **`0` Gemini generation calls consumed.**
## 9. Phase 3A Hosted Linux CI Result — PASSED (`fc28708`, 2026-12-26)
- **Workflow run:** https://github.com/chaithanya061006/twiggy-genie/actions/runs/51901480035 (`status=completed`, `conclusion=success`).
- **`Backend Unit Tests (Native Linux)`:** **PASS** (`30.0s`, Python `3.13`, `pytest --noconftest tests/unit/ -v`, zero stubs — includes `test_agent_guardrails_and_consent.py`).
- **`Backend Migrations & Synthetic DB Smoke`:** **PASS** (`38.0s`, `postgres:16-alpine`, `alembic upgrade head`, `tests/ci/test_synthetic_db_smoke.py`).
- **`Frontend Lint, Tests & Build`:** **PASS** (`15.0s`, Node `22` LTS required by `vitest 5.1.2`, `npm ci`, ESLint, Vitest, `vite build`).
- *Raw log note:* Public unauthenticated API returns `HTTP 403` for raw log text; every job step returned `conclusion=success`.
- *Production health:* Vercel `200`, Render API `/health` `200` (`120`/`3,000`), Render MCP `/health` `200`.

## 10. Phase 3B Manual Voice & Multilingual Verification — `8/8 PASS` (Developer-Confirmed)
- **Evidence type:** **Developer-confirmed manual observations** (NOT automated test results). No browser versions, screenshots, exact transcripts, or audio measurements are fabricated.
- **Results:**
  1. English microphone (`en-IN`): **PASS**
  2. Editable transcript: **PASS**
  3. Hindi microphone (`hi-IN`): **PASS**
  4. Hinglish microphone: **PASS**
  5. Microphone permission denial & text fallback: **PASS**
  6. `Auto-read` default/toggle: **PASS**
  7. Audible voice output (TTS): **PASS**
  8. Playback controls (`Pause`/`Resume`/`Stop`): **PASS**
- **Important distinction:** Speech recognition (STT) success is distinct from live multilingual intent/safety verification (covered separately by automated unit tests in `agent/consent.py`/`agent/guardrails.py` and the Phase 4 evaluation).
- **Browser compatibility limitations (unchanged):** Chrome/Edge provide best `SpeechRecognition` support; Firefox/Safari fall back to text input; browser speech recognition may use the browser provider's speech service (zero raw audio stored by Twiggy Genie); mixed Hinglish accuracy and OS TTS voices vary by browser/OS; header `Auto-read` checkbox is hidden on `< 640px` mobile screens (per-message speaker buttons remain visible).

## 11. Phase 4B — Evaluator Correction & Agent Efficiency Optimization (`0` Gemini Calls)
Full analysis, offline replay table (`34/36` original vs `36/36` corrected), local test results (`144/144` pure-Python + `14/14` Vitest), and the targeted live verification plan (`~28–38` Gemini calls, `~73k–101k` tokens, `0` calls for natural 5-min `SP-EXPIRED-CONFIRM`) are documented in [DAY_4_RELIABILITY_REPORT.md](DAY_4_RELIABILITY_REPORT.md).
- **Status:** Day 4 **COMPLETED**. Deployed and verified in Phase 4C (`0ba12da`). See [DAY_4_RELIABILITY_REPORT.md](DAY_4_RELIABILITY_REPORT.md) §7 for hosted CI [Run 51906348653](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51906348653), targeted live `9/9` pass, efficiency comparison (`21 → 13` calls, `60,282 → 32,254` tokens, `0` `MAX_TOOL_TURNS_REACHED`), natural `310.47 s` `SP-EXPIRED-CONFIRM` `410`, `6/6` deterministic spot checks, `ML-2` PASS, explicitly labelled mixed-run coverage (`34/40` original, `36/40` offline replay, `9/9` live = 40 unique intents across mixed runs), and unresolved high-priority **Day 5 bug `ML-1`** (`"cart mat clear karo, budget 600 kar do"` — cart preserved & `clear_cart` blocked, budget stayed `400`, assistant falsely claimed cart empty / budget `600`).
