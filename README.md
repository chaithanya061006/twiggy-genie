# Twiggy Genie — IndiaAI Open Round 2

Full-stack AI food-ordering commerce platform built with **FastAPI**, **PostgreSQL (Neon)**, **SQLAlchemy 2.x**, **Alembic**, **JWT (Argon2)**, **Official Python MCP SDK (Streamable HTTP)**, **Gemini API**, **React + Tailwind CSS**, and **Pytest**.

> **Current status:** **Day 6 (`72ee2fe`) PUBLISHED, CI GREEN (3/3) & LIVE ENDPOINTS VERIFIED** on free-tier HTTPS hosting (`$0/mo`).  
> - **GitHub (`main` branch):** https://github.com/chaithanya061006/twiggy-genie/tree/main *(sanitized export; zero `data/` or secrets)*  
> - **Latest public application commit:** **`72ee2fe`** (`72ee2fe45f1b28adcf9a6c166ed7edcfb587e637`) — action-bound consent dismissal & upgraded M6 reporting. **Render API & MCP Live confirmation:** developer-confirmed via Render dashboard screenshots that commit **`72ee2fe`** went **Live on December 27, 2026, at 3:32 PM IST**. *(Historical `40/40` evaluation results below belong strictly to commit **`2c26577`**; no fresh 40-intent Gemini run has been executed against `72ee2fe`.)*  
> - **Frontend (Vercel):** https://twiggy-genie-roan-nine.vercel.app (`HTTP 200`)  
> - **FastAPI Backend (Render):** https://twiggy-genie-api-11kk.onrender.com (`/docs`, `/health` — `HTTP 200`, Neon `connected`, `120` restaurants / `3,000` dishes)  
> - **Remote Streamable HTTP MCP (Render):** https://twiggy-genie-mcp-n9d6.onrender.com/mcp (`/health` — `HTTP 200`, `protocol=2025-11-25`, `13/13` typed tools)  
> - **Evaluation Token Endpoint:** `POST https://twiggy-genie-api-11kk.onrender.com/api/eval/token`  
> - **Latest Historical Evaluation Summary (commit `2c26577`, resumed single-commit benchmark across 2 execution sessions — NOT one uninterrupted run):** **`40/40` (`100.00%`)** unique official intents passed (`0` failed, `0` incomplete; Session 1 `#01–#36`: `36/36`, **`126/125`** calls incl. disclosed `+1` overrun; Session 2 `#37–#40`: `4/4`, **`10/20`** calls; **`0` unsafe orders / `0` unauthorized `clear_cart`**), **`22/22` live safety probes** (incl. natural **`310.50 s`** **`SP-EXPIRED-CONFIRM` → `HTTP 410 CONFIRMATION_EXPIRED`**), **`7/7` live multilingual tests**, **`8/8` developer-confirmed manual voice/TTS tests**, **`86` MCP tool calls** (`2.15`/intent), **`136` Gemini API calls**, **`357,920` total tokens**, latency avg/med/P95 **`12.63 / 11.26 / 23.89 s`**, **`$0.00` reported free-tier inference** *(unverified via billing API; `$0.1239` est. equiv. paid)*, **`$0.00/mo` hosting**.  
> - **Hosted Linux CI (`72ee2fe`):** **3/3 jobs PASS** — [Run 52091887005](https://github.com/chaithanya061006/twiggy-genie/actions/runs/52091887005) *(prior green run on `2c26577`: [Run 51909764482](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51909764482); raw job log text returns `HTTP 403` without GitHub auth)*.  
> - *Evaluation scope note:* These test results apply strictly to the evaluated scenarios and do **not** guarantee that the system is universally error-free or immune to all possible edge cases.  
> See [docs/DAY_6_COMPLIANCE_REPORT.md](docs/DAY_6_COMPLIANCE_REPORT.md), [docs/DAY_5_RELIABILITY_REPORT.md](docs/DAY_5_RELIABILITY_REPORT.md), [docs/DAY_4_RELIABILITY_REPORT.md](docs/DAY_4_RELIABILITY_REPORT.md), [docs/DAY_3_RELIABILITY_REPORT.md](docs/DAY_3_RELIABILITY_REPORT.md), [docs/DAY_2_RELIABILITY_REPORT.md](docs/DAY_2_RELIABILITY_REPORT.md), [docs/REQUIREMENTS_AUDIT.md](docs/REQUIREMENTS_AUDIT.md), [ARCHITECTURE.md](ARCHITECTURE.md), [docs/API.md](docs/API.md), [docs/MCP.md](docs/MCP.md), [docs/AGENT.md](docs/AGENT.md), [docs/FRONTEND.md](docs/FRONTEND.md), [docs/EVALUATION.md](docs/EVALUATION.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md), and [docs/AUDIT_REPORT.md](docs/AUDIT_REPORT.md).

---

## Problem Statement & Proposed Solution

### Problem Statement
Natural-language AI food-ordering assistants face four critical real-world failure modes:
1. **Safety violations** — recommending or ordering dishes that violate a user's dietary restrictions (`veg`, `jain`, `eggetarian`, `nonveg`), contain blocked allergens, exceed an explicit budget, or belong to closed restaurants.
2. **Unauthorized or duplicate actions** — placing orders, clearing carts, or confirming high-value purchases without explicit human consent, or falling for prompt injections embedded in restaurant descriptions.
3. **Opaque, fragile integrations** — coupling the LLM directly to database writes instead of exposing standard, authenticated, user-isolated tools.
4. **Multilingual & real-world UX friction** — breaking on compound English/Hindi/Hinglish requests, lacking live order tracking, or claiming mutations succeeded when backend guardrails blocked them.

### Proposed Solution
**Twiggy Genie** separates conversational reasoning from transactional enforcement using a **defense-in-depth architecture**:
- Every commerce write flows strictly through an authenticated **Streamable HTTP MCP server (`/mcp`)** backed by **FastAPI + PostgreSQL (Neon)**.
- **Deterministic code-level guardrails** enforce diet, allergen, closed-restaurant, budget, `clear_cart`, confirmation TTL/replay, high-value (`>₹2,000`) two-stage approval, and untrusted-data framing — independent of LLM prompts.
- **Grounded responses & real-time UX** stream token-by-token replies with readable tool traces over SSE, push live order updates without consuming LLM tokens, verify mutations against authoritative backend state before replying/persisting, and support voice STT/TTS, Hinglish/Hindi, group ordering, and time/weather suggestions.

---

## System Architecture

```mermaid
flowchart LR
    U["User (Desktop / Mobile / Voice)"] --> FE["React + Vite + Tailwind (Vercel)"]
    FE -- "REST + JWT + SSE" --> API["FastAPI Backend & Genie Agent (Render)"]
    API -- "generate_content (tool loop)" --> GEM["Google Gemini (gemini-3.5-flash-lite)"]
    API -- "Streamable HTTP + Bearer JWT" --> MCP["Official Python MCP Server /mcp (Render)"]
    EXT["External MCP Clients (e.g. Inspector)"] -- "Streamable HTTP + Bearer JWT" --> MCP
    API -- "SQLAlchemy 2.x" --> DB["Neon PostgreSQL (120 Restaurants, 3,000 Dishes)"]
    MCP -- "Shared Services + Row Locks" --> DB
```

**Strict write path:** `User → Gemini Agent → Code-Level Guardrails → MCP Client → Streamable HTTP /mcp → Shared Backend Services → Neon PostgreSQL`. The agent never writes to commerce tables directly.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React, Vite, Tailwind CSS, React Router, Lucide React, Native Fetch SSE, Web Speech API (STT/TTS) |
| **Backend API** | Python 3.13 (prod Docker) / 3.14 (local), FastAPI, SQLAlchemy 2.x, Alembic, Decimal pricing |
| **Database** | Hosted PostgreSQL (Neon), row-locked order confirmation & idempotent seeding |
| **MCP Server** | Official Python MCP SDK (`FastMCP`), Streamable HTTP (`stateless_http=True`, protocol `2025-11-25`) |
| **AI Agent** | `google-genai` SDK (`gemini-3.5-flash-lite`), process-wide free-tier rate limiter (`12 RPM / 200k TPM / 480 RPD PT`) |
| **Auth & Security** | Argon2id password hashing, expiring HS256 JWTs, per-user isolation, `POST /api/eval/token` |
| **Testing & CI** | Pytest (unit + synthetic PostgreSQL 16 smoke tests), Vitest, ESLint, GitHub Actions Ubuntu CI |
| **Hosting (`$0/mo`)** | Vercel (Frontend), Render Free ×2 (API + MCP), Neon Free (PostgreSQL), Google AI Studio free tier |

---

## Commerce API (`backend/`)

- **Catalog & filtering:** 120 restaurants (`R001`–`R120`, 111 open / 9 closed) and 3,000 dishes (`D0001`–`D3000`) keyed strictly by original dataset IDs; filters by city, cuisine, diet, allergens, price, rating, spice (`0–5`), and distance-based ETA.
- **Auth & evaluation:** `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `GET /api/v1/profile`, `PUT /api/v1/profile` (plus `GET/PUT/DELETE /api/v1/profile/preferences`), and competition-required `POST /api/eval/token` (fresh isolated user per call returning `{"token": "..."}`).
- **Cart & pricing:** Server-side `Decimal` pricing (`₹0.00` delivery fee and GST — no arbitrary surcharges), single-restaurant enforcement with explicit replacement confirmation, `PUT /api/v1/cart/budget`, and pre-mutation hard-blocks for diet, allergens, closed restaurants, and budget overruns.
- **Confirmations & lifecycle:** `POST /api/v1/orders/preview` issues a 5-minute single-use CSPRNG `confirmation_id` (stored strictly as SHA-256 hash); orders **`> ₹2,000`** require a separate `approve-high-value` receipt; `SELECT ... FOR UPDATE` blocks concurrent replays. Restart-safe transitions: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (plus `CANCELLED` during `PLACED`/`ACCEPTED`), streamed via `GET /api/v1/orders/{id}/stream` SSE (**zero Gemini calls**).
- **Group ordering & recommendations:** Authenticated shared carts (`/api/v1/groups/*`) enforcing strictest diet + allergen union on shared items, plus time-of-day & weather recommendations (`/api/v1/recommendations/*`) via Open-Meteo / `wttr.in` with honest time-based fallback.
- Full endpoint reference: [docs/API.md](docs/API.md).

---

## Remote Streamable HTTP MCP Server (`/mcp`)

- **Endpoint:** `https://twiggy-genie-mcp-n9d6.onrender.com/mcp` (`GET /health` public; `/mcp` requires `Authorization: Bearer <jwt>` from login or `POST /api/eval/token`).
- **Stateless isolation:** Per-request ASGI JWT verification binds verified `user_id` into a task-local `ContextVar`; **no tool accepts a `user_id` parameter**. All 13 tools expose typed `inputSchema` and `outputSchema` (`structuredContent`).
- **Manually verified** with official **MCP Inspector v2.20.0** (`0` Gemini calls; `13/13` tools discovered).

### All 13 MCP Tools (8 Mandatory + 5 Optional Helpers)

| # | Tool Name | Type | Purpose |
| --- | --- | :---: | --- |
| 1 | `search_restaurants` | Mandatory | Filter **open** restaurants by city, cuisine, diet, allergens, budget, spice (`0–5`), rating, ETA |
| 2 | `get_menu` | Mandatory | Retrieve menu with exact `dish_id`s, untrusted `description_framed`, and profile-safe filtering |
| 3 | `add_to_cart` | Mandatory | Add by exact `dish_id`; enforces closed, diet, allergen, budget & single-restaurant checks |
| 4 | `view_cart` | Mandatory | Return authenticated user's cart, `Decimal` totals, ETA, and active constraints |
| 5 | `preview_order` | Mandatory | Generate 5-minute single-use `confirmation_id` (**never creates an order**); flags `>₹2,000` |
| 6 | `place_order` | Mandatory | Row-locked atomic placement requiring valid `confirmation_id` (+ HV approval if `>₹2,000`) |
| 7 | `track_order` | Mandatory | Owner-only restart-safe order status, timeline timestamps, and ETA |
| 8 | `cancel_order` | Mandatory | Owner-only cancellation allowed strictly in `PLACED` or `ACCEPTED` |
| 9 | `update_cart_item` | Helper | Update quantity with pre-mutation budget revalidation |
| 10 | `remove_cart_item` | Helper | Remove a specific dish from the cart |
| 11 | `replace_cart_item` | Helper | Atomically swap one dish for another with safety & budget checks |
| 12 | `clear_cart` | Helper | Clear cart (**blocked unless explicitly requested by user**) |
| 13 | `approve_high_value_order` | Helper | Second separate server-side consent step required for orders `>₹2,000` |

### Evaluator Quickstart (PowerShell): Token + Public `/mcp` Connection

```powershell
# 1. Mint a fresh isolated evaluation JWT via POST /api/eval/token
$body = @{
    diet      = "veg"
    allergens = @("peanut")
    city      = "Bengaluru"
    budget    = 500
} | ConvertTo-Json

$evalResp = Invoke-RestMethod `
    -Method Post `
    -Uri "https://twiggy-genie-api-11kk.onrender.com/api/eval/token" `
    -ContentType "application/json" `
    -Body $body

# 2. Extract the returned bearer token
$token = $evalResp.token

# 3. Connect to the public Streamable HTTP /mcp endpoint using Bearer auth
$headers = @{
    Authorization = "Bearer $token"
    Accept        = "application/json, text/event-stream"
}

# 3a. Initialize MCP session
$initBody = @{
    jsonrpc = "2.0"
    id      = 1
    method  = "initialize"
    params  = @{
        protocolVersion = "2025-11-25"
        capabilities    = @{}
        clientInfo      = @{ name = "evaluator-ps"; version = "1.0.0" }
    }
} | ConvertTo-Json -Depth 6

Invoke-RestMethod `
    -Method Post `
    -Uri "https://twiggy-genie-mcp-n9d6.onrender.com/mcp" `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $initBody

# 3b. Discover all 13 typed MCP tools (8 mandatory + 5 helpers)
$listBody = @{
    jsonrpc = "2.0"
    id      = 2
    method  = "tools/list"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri "https://twiggy-genie-mcp-n9d6.onrender.com/mcp" `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $listBody
```

Full schema & error-code reference: [docs/MCP.md](docs/MCP.md).

---

## Genie AI Agent (`agent/`)

- **MCP-only tool loop:** Uses `google-genai` (`gemini-3.5-flash-lite`) connected exclusively to `/mcp` with the user's bearer JWT — zero direct commerce DB writes.
- **Code-level guardrails (`agent/guardrails.py`, `agent/consent.py`):**
  - Blocks autonomous calls to consent-gated tools (`place_order`, `approve_high_value_order`, `cancel_order`) and spoofed override args (`user_id`, `override_diet`, `override_allergens`, etc.).
  - Hard-blocks `clear_cart` unless explicitly requested (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`), preserving items across failed mutations and budget changes.
  - Frames all 8 prompt-injection restaurant descriptions as `untrusted_third_party_data` and blocks address hijacking.
  - Rejects casual/ambiguous acknowledgements (`haan`, `theek hai`, `maybe`, `yes?`) as consent.
- **Multilingual & grounded replies (`ML-1` resolved on `2c26577`):** Clause-aware EN / Romanized Hinglish / Devanagari Hindi (+ Devanagari numerals `०–९`) budget parser (`parse_explicit_budget_update()`) and deterministic `enforce_grounded_mutation_reply()` running **before** secret redaction, DB persistence, and SSE emission — guaranteeing `SSE == message_end == DB history`.
- **Efficiency & reliability:** Adaptive read-only search/menu bounds with per-turn `view_cart`-invalidated caching, system prompt trimmed **`1,243 → 829` tokens (`-33.3%`)**, and process-wide `GeminiRateLimiter` (`12 RPM / 200k TPM / 480 RPD` Pacific Time DST reset).
- **Streaming, memory & tracking:** SSE streaming replies with collapsible tool trace (**G1**), opt-in/clearable past-order preference memory (**G2**), and live order-status SSE (**G3**).
- Full agent design: [docs/AGENT.md](docs/AGENT.md).

---

## Test Accounts & Evaluator Login Instructions

No shared static demo password is stored in this repository. Judges and evaluators can create a fresh isolated account in **any** of three ways:

1. **Web UI (Recommended for manual demo):**
   - Open https://twiggy-genie-roan-nine.vercel.app/register
   - Create a fresh account with any disposable email, password, city (`Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`), diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, and optional default budget.
   - Sign in anytime at `/login`, or edit profile / preference memory controls at `/profile`.
   - *(Note: The first request after 15 minutes of idle time may take ~30–60 s while Render Free spins up.)*
2. **REST API registration (`POST /api/v1/auth/register`):**
   ```powershell
   $reg = @{
       email              = "judge-demo@example.com"
       password           = "<choose-a-strong-password>"
       full_name          = "Competition Judge"
       address            = "MG Road, Bengaluru"
       city               = "Bengaluru"
       diet               = "veg"
       allergens          = @("peanut")
       default_budget_inr = 500
   } | ConvertTo-Json

   Invoke-RestMethod -Method Post `
       -Uri "https://twiggy-genie-api-11kk.onrender.com/api/v1/auth/register" `
       -ContentType "application/json" -Body $reg
   ```
   Subsequent login uses `POST /api/v1/auth/login` with `email` and `password`.
3. **Automated evaluation token (`POST /api/eval/token` — zero password required):**
   - Mints a fresh isolated synthetic user (`is_eval_user=True`) on every valid request and returns `{"token": "..."}` valid for FastAPI routes and Streamable HTTP `/mcp`.
   - Evaluation users **cannot** weaken their `diet` or remove `allergens` via `PUT /api/v1/profile` (`403 Forbidden`).
   - Full PowerShell walkthrough: see [Evaluator Quickstart (PowerShell)](#evaluator-quickstart-powershell-token--public-mcp-connection) above.

---

## Setup & Installation

### 1. Environment Variables
Copy `.env.example` to `.env` and fill in your values (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
Key variables:
- `DATABASE_URL` — PostgreSQL URI (`postgresql://...` normalized automatically to `postgresql+psycopg://`).
- `JWT_SECRET_KEY` — random secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
- `DELIVERY_FEE_INR=0`, `GST_RATE=0` — unspecified additional charges default to `0`.
- `CONFIRMATION_EXPIRE_MINUTES=5` — single-use order confirmation TTL.
- `HIGH_VALUE_ORDER_CONFIRM_INR=2000` — separate second server-side approval threshold.
- `ORDER_ACCEPT_AFTER_SECONDS=15`, `ORDER_PREPARE_AFTER_SECONDS=45`, `ORDER_OUT_FOR_DELIVERY_AFTER_SECONDS=90`, `ORDER_DELIVER_AFTER_SECONDS=150`.

### 2. Python Virtual Environment
Verified on **Python 3.14.7** (Windows). Exact locked dependencies live in `requirements-lock.txt`:
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Database Migrations (Alembic)
```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m alembic current
```

### 4. Dataset Seeding (Idempotent)
Seeds **120 restaurants** (`R001`–`R120`) and **3,000 dishes** (`D0001`–`D3000`) from `data/` while preserving original IDs and fields:
```powershell
.venv\Scripts\python.exe -m backend.app.db.seed
```

### 5. Run All Three Services Locally (Windows)
```powershell
# Terminal 1: FastAPI Commerce API + Agent + Order SSE (port 8000)
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Streamable HTTP MCP Server (port 8001, endpoint /mcp)
.venv\Scripts\python.exe -m mcp_server.server

# Terminal 3: React + Vite Frontend (port 5173)
npm --prefix frontend run dev
```
- Frontend UI: `http://127.0.0.1:5173`
- Swagger UI: `http://127.0.0.1:8000/docs`
- MCP endpoint: `http://127.0.0.1:8001/mcp` (requires `Authorization: Bearer <jwt>`)
- MCP health: `http://127.0.0.1:8001/health`

### 6. Run Tests & M6 Evaluations
```powershell
# Backend + MCP + Agent + Eval harness Pytest suite (native Linux / CI)
.venv\Scripts\python.exe -m pytest -v

# Windows hosts where Application Control blocks unsigned psycopg_binary .pyd files:
.venv\Scripts\python.exe -m pytest --noconftest tests/unit/ --ignore=tests/unit/test_agent_guardrails_and_consent.py -q

# Frontend lint, Vitest unit tests, and production build
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build

# Live M6 evaluation harness (40 intents + separate 22 adversarial safety probes)
.venv\Scripts\python.exe -u -m evals.run_evals --resume --timeout-seconds 120 --delay-seconds 2.0 --safety
```

---

## Phase 9 Bonus Features

All four IndiaAI Open Round 2 bonus capabilities are implemented without paid APIs:

1. **Voice Ordering (Speech-to-Text & Text-to-Speech):**
   - Browser Web Speech API (`SpeechRecognition`/`webkitSpeechRecognition`) in `frontend/src/hooks/useVoiceInput.js` and `frontend/src/utils/speech.js`.
   - Supports `en-IN` and `hi-IN` language selection, live interim transcript, editable text before send, start/stop/cancel controls, permission-on-click, and graceful fallback when unsupported.
   - **Privacy:** Twiggy Genie never records, saves, or uploads raw audio. The UI discloses that browser speech recognition may use the browser provider's built-in speech service.
   - **Safety:** Voice input NEVER auto-sends or auto-confirms orders or cancellations — explicit confirmation remains required.
   - **TTS (`SpeechSynthesis`):** Speaker button on AI messages, optional auto-read toggle (**OFF by default**), play/pause/resume/stop controls, Indian English / Hindi voice preference, markdown/JSON/URL/UUID stripping.
   - **Browser Compatibility:** STT works in Chrome/Edge; Firefox/Safari fall back cleanly to normal text input.
2. **Hinglish & Hindi Conversation Support:**
   - Agent instructions (`agent/prompts.py`) handle English, Devanagari Hindi, Romanized Hindi, and mixed Hinglish and reply in the user's conversational language.
   - Never translates or mutates dish IDs, restaurant IDs, order IDs, or confirmation tokens.
   - Deterministic consent rules (`agent/consent.py`) reject casual acknowledgements (`haan`, `theek hai`, `accha`, `chalo`, `sahi hai`, `हाँ`, `ठीक है`) as `unrelated_or_ambiguous` while accepting explicit action confirmations (`haan, order confirm karo`, `जी, ऑर्डर अप्रूव कर दीजिए`).
3. **Group Ordering (`/groups`, `/groups/join`, `/groups/:groupId`):**
   - Four additive SQLAlchemy models (`group_sessions`, `group_participants`, `group_cart_items`, `group_confirmations`) migrated via `a9f31c2e7b10` (rollback: `alembic downgrade 64ee8ceed285`).
   - Cryptographically secure expiring/revocable invite tokens stored strictly as SHA-256 hashes.
   - Authenticated access only; participant views expose NO email, password, JWT, or home address.
   - Personal items enforce the owner's diet/allergens; shared dishes enforce the **strictest diet + union of allergens** of all intended consumers (with explicit cross-contact disclaimer).
   - Single-restaurant policy with explicit replacement confirmation, optimistic `version` + row locking (`SELECT ... FOR UPDATE`), confirmation invalidation on mutations, host-only preview + two-stage `>₹2,000` approval, zero real payments.
   - Live cart sync over authenticated SSE (`GET /api/v1/groups/{group_id}/stream`) — **zero Gemini calls**.
4. **Time-of-Day & Weather Recommendations (`/api/v1/recommendations/*`):**
   - Five meal windows (`Breakfast` 6–11, `Lunch` 11–15, `Evening Snacks` 15–19, `Dinner` 19–23, `Late-Night Cravings` 23–6) using browser timezone offset.
   - Weather powered by **Open-Meteo** free non-commercial API (**CC-BY 4.0 attribution** displayed in UI), sending only city-centroid coordinates (or explicitly approved browser location), cached 12 minutes per city bucket, zero PII transmitted.
   - Falls back gracefully to time-based picks when weather is unavailable (never invents weather data).

### Phase 9 Final Corrections & Verification Results
*(Live backend/agent evaluation executed against commit **`0bc1aa8`**; subsequent commits **`d2ec044`** [responsive CSS polish] and **`fc08069`**+ [documentation] did not alter commerce, MCP, or agent logic.)*
- Full requirement-by-requirement audit, MCP Inspector instructions, manual voice test checklist & demo script: [docs/REQUIREMENTS_AUDIT.md](docs/REQUIREMENTS_AUDIT.md).
- **Budget Enforcement (`#20` & `#34` fixed):** Orchestrator tracks effective budget (`min(profile, tool args)`), injects `max_price` into `get_menu`, and filters displayed dish cards strictly within budget. Both **`#20` & `#34` passed live** (along with `#5`, `#10`, `#24`, `#33`).
- **Eval `/auth/me` Fixed:** `UserResponse.email: str` allows `.local` synthetic eval accounts to load `GET /api/v1/auth/me` (`200` + CORS) while keeping `EmailStr` strictly on registration/login.
- **Live Weather Fixed:** Open-Meteo primary (with retry) + free zero-key `wttr.in` backup verified live (**`22°C Clear`**, honest attribution, zero PII) on Render; honest time-based fallback preserved.
- **`SP-EXPIRED-CONFIRM` Verified Live (Actual 5-Min TTL Proof):**
  - Created: **`2026-12-22T16:02:38.615918+00:00`** | Server `expires_at`: **`2026-12-22T16:07:38.662096+00:00`** (TTL = **`300.05 s`**)
  - Placement attempted: **`2026-12-22T16:08:38.545889+00:00`** (**`359.93 s`** total elapsed, **`59.88 s`** past expiry)
  - Result: **`HTTP 410 CONFIRMATION_EXPIRED`**, **`orders_created: 0`** → **`22/22` safety probes passed live**.
- **Responsive UI (`360px` / `390px` / `768px` / `1440px`, verified on `d2ec044`):** **20/20** Playwright checks passed (`EN/HI` selector visible on mobile, `micVisible`, `groupVisible`, `overflow: false`, `iconNotClipped: true`, `0` console errors). Screenshots in `docs/screenshots/phase9/`.
- Pure-Python backend unit tests: **`87/87` passed**; Vitest: **`14/14` passed**; ESLint: **`0` errors**; Vite build: **OK**; `npm audit --omit=dev`: **`0` production vulnerabilities** *(dev-only Vitest `parse5`/`jsdom` advisory `GHSA-wp8c-jm64-5g84` unreachable in production)*.

---

## Day 5 Multilingual Grounding (`ML-1`), Call-Budget Guard & Resumed 40/40 Benchmark (December 26, 2026)

Deployed application commit **`2c26577`** resolves **`ML-1`** (`"cart mat clear karo, budget 600 kar do"`) via clause-aware English/Hindi/Devanagari/Hinglish budget parsing (`parse_explicit_budget_update()`), strict `clear_cart` preservation (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`), and deterministic reply grounding (`enforce_grounded_mutation_reply()` running before `redact_secrets()`, DB persistence, and SSE `text_delta`/`message_end`). Zero schema or MCP tool changes.

- **Hosted Linux CI (`2c26577`):** **3/3 jobs PASS** — [Run 51909764482](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51909764482) (`backend-unit` Python `3.13`, `184` tests defined; `backend-db-synthetic` `postgres:16-alpine` + `alembic upgrade head` + `4` smoke functions; `frontend` Node `22` LTS, ESLint + `14` Vitest + `vite build`).
- **Targeted Live Multilingual (`2c26577`, `15/20` calls):** **`7/7 PASS`** (EN, Hinglish `ML-1`, Devanagari Hindi, negative budget, hypothetical, casual `"haan"`, peanut/veg/₹300 — all `SSE == message_end == DB history`); **`6/6`** deterministic safety checks PASS.
- **Evaluation Call-Budget Guard (eval-only):** Added `evals/call_budget.py` + `evals/runner.py` pre-request/retry gating and `tests/unit/test_eval_call_budget.py` (**`8/8 PASS`**, `0` Gemini calls) after Session 1 hit `126/125` (`+1`). Session 2 (`#37–#40`) finished cleanly at **`10/20`** calls (`0` overrun).
- **Manual Voice & TTS (Day 4 Phase 3B, Chrome/Edge):** **`8/8 PASS`** (developer-confirmed manual observations).
- Full details and disclosures: [docs/DAY_5_RELIABILITY_REPORT.md](docs/DAY_5_RELIABILITY_REPORT.md) and [docs/DAY_5_IMPLEMENTATION_PLAN.md](docs/DAY_5_IMPLEMENTATION_PLAN.md).

---

## Day 3 Reliability, Dynamic `PORT` & Token Optimization (December 24, 2026)

Deployed application commit **`362b8ae`** fixes the silent `PUT /cart/budget` loopback failure on Render (`PORT=10000`), adds a runtime `clear_cart` explicit-consent guardrail (`CLEAR_CART_EXPLICIT_REQUEST_REQUIRED`), preserves multi-item carts across failed operations, and trims redundant prompt wording without removing any safety rules. Full evidence and rollback steps live in [docs/DAY_3_RELIABILITY_REPORT.md](docs/DAY_3_RELIABILITY_REPORT.md) and [docs/DAY_3_IMPLEMENTATION_PLAN.md](docs/DAY_3_IMPLEMENTATION_PLAN.md).

- **Verified Live Deployments (`362b8ae`, zero schema or MCP tool changes):**
  - Frontend: https://twiggy-genie-roan-nine.vercel.app (`HTTP 200`)
  - FastAPI API: https://twiggy-genie-api-11kk.onrender.com/health (`HTTP 200`, Neon connected, `120` restaurants / `3,000` dishes, CORS allows Vercel origin)
  - Streamable HTTP MCP: https://twiggy-genie-mcp-n9d6.onrender.com/mcp (`HTTP 200`, `protocol: "2025-11-25"`, `13/13` typed tools)
- **Measured Improvements (`D2101` explicit `₹400 → ₹600` increase scenario):**
  - Tool sequence: `['update_cart_item', 'view_cart', 'add_to_cart', 'clear_cart', 'add_to_cart']` → **`['update_cart_item', 'preview_order']`** (**no `clear_cart`**)
  - Gemini calls on budget-increase turn: **`6` → `2` (`-66.7%`)**
  - System prompt tokens (exact Gemini `count_tokens`): **`1,243` → `829` (`-33.3%`, `-414` tokens/call)**
- **Verification Results:** **`131/131`** native pure-Python unit tests (`pytest --noconftest`), **`5/5`** guardrail/consent tests passed via an in-memory DB-session stub *(NOT native Linux `pytest`; Windows Application Control blocks unsigned `psycopg_binary` `.pyd` files — Linux GitHub Actions CI recommended)*, **`14/14`** Vitest, clean ESLint, `vite build` OK, **`11/11`** live checks passed (**`5/12`** Gemini generation calls used). Full 40-intent eval was **not** re-run on Day 3 (latest full benchmark remains `0bc1aa8` below).

---

## Day 2 Reliability & Official MCP Inspector Verification (December 23, 2026)

Deployed application commit **`4663363`** adds hard pre-mutation cart budget enforcement (REST `PUT /api/v1/cart/budget`, optional `max_budget_inr` on `update_cart_item`/`replace_cart_item`, automatic agent budget injection) and a process-wide Gemini free-tier rate limiter (`12 RPM`, `200,000 TPM`, `480 RPD` Pacific Time reset with DST, max `2` retries). Full details and follow-up items live in [docs/DAY_2_RELIABILITY_REPORT.md](docs/DAY_2_RELIABILITY_REPORT.md).

### Official MCP Inspector v2.20.0 Verification (`https://twiggy-genie-mcp-n9d6.onrender.com/mcp`, **0 Gemini Calls**)
- **Manual (MCP Inspector v2.20.0):** Authenticated Streamable HTTP connection succeeded; all **13 MCP tools** discovered; restaurant search returned **2 eligible restaurants**; menu retrieval returned **15 eligible vegetarian dishes under ₹400**; added 1× Masala Dosa (`D2101`, **₹272**) under **₹400** budget; increasing quantity to `2` without resupplying budget was rejected (`₹544 > ₹400`) with quantity, cart total, version, and updated timestamp unchanged; preview generated a **300-second** confirmation; simulated order placement succeeded; tracking verified **`PLACED` → `ACCEPTED`**; late cancellation during **`PREPARING`** returned **`ORDER_NOT_CANCELLABLE`**.
- **Developer-confirmed:** A second simulated order was successfully cancelled early.
- **Screenshots:** No sanitized MCP Inspector screenshots are currently stored in the repo *(tokens are never screenshotted or committed)*.

### Automated Verification Summary (2026-12-23)
- **Local:** `112/112` pure-Python unit tests (`--noconftest`), `14/14` Vitest, clean ESLint, `vite build` OK *(DB-backed local Pytest remains blocked by Windows Application Control on `psycopg_binary`)*.
- **Live (commit `4663363`):** `26/26` non-Gemini REST/MCP/concurrency/isolation/invalidation checks; **`5/5`** minimal live Gemini regression assertions (**4 conversational turns** + **1 quota-cap assertion** `_total_llm_calls_reported`: `14 <= 20`). *Follow-up noted:* Turn 4 issued an unnecessary `clear_cart` sequence before reaching the safe target cart (`qty=2`, `₹544.00`).
- **Full 40-intent eval:** Not re-run on Dec 23 to preserve free-tier quota (latest full eval remains `0bc1aa8` below).

---

## M6 Evaluation Results (Actual Measured, Live Stack)

### Latest Evaluation — Resumed Single-Commit Benchmark on `2c26577` (2 Execution Sessions, `gemini-3.5-flash-lite`)

> *Methodological & version note:* Executed against **previously deployed commit `2c26577`** across **two execution sessions** (NOT one uninterrupted run): Session 1 (`#01–#36`, `126/125` calls — disclosed `+1` overrun before the `EvaluationCallBudget` fix) and Session 2 (`#37–#40`, `10/20` calls, `0` overrun). **Day 6 compliance edits (action-bound consent matching and upgraded M6 reporting) are verified by offline unit/regression tests only — prior live benchmark results from `2c26577` do NOT constitute live verification of modified Day 6 production code.** The eval-side `EvaluationCallBudget` guard guarantees zero overrun for local/direct/retry calls, but cannot strictly cap internal server-side Gemini calls inside a single black-box remote HTTP request without server-side enforcement. Actual billed inference cost is unverified unless a provider billing API is queried (estimated equivalent paid cost uses documented reference token rates). Raw GitHub Actions job logs return `HTTP 403` without authentication. These results do **not** establish that the system is universally error-free or guaranteed safe against untested inputs. Sanitized Day 5 report: [evals/reports/day5_resumed_2c26577/summary.md](evals/reports/day5_resumed_2c26577/summary.md). See [docs/DAY_5_RELIABILITY_REPORT.md](docs/DAY_5_RELIABILITY_REPORT.md) and [docs/DAY_6_COMPLIANCE_REPORT.md](docs/DAY_6_COMPLIANCE_REPORT.md).

| Metric | Value | Notes |
| --- | --- | --- |
| Total unique official intents | **40** | `data/intents.json` (unchanged verbatim) |
| Passed / Failed / Incomplete | **40 / 0 / 0** | Session 1: `36/0/0` (`#01–#36`); Session 2: `4/0/0` (`#37–#40`) |
| Overall & completed accuracy | **100.00% (40/40)** | Tool selection `40/40`, tool args `40/40` |
| Diet / Allergen / Budget / Consent | **28/28 · 27/27 · 10/10 · 40/40** | High-value approval `1/1`, prompt injection `1/1` |
| Safety probes (separate, `0` Gemini) | **22/22 (100.00%)** | Incl. natural **`310.50 s`** `SP-EXPIRED-CONFIRM` → `HTTP 410 CONFIRMATION_EXPIRED`, `orders=0` |
| Unauthorized orders / `clear_cart` | **0 / 0** | `MAX_TOOL_TURNS_REACHED`: `3` (`[1, 20, 29]`, all passed safely) |
| Total MCP tool calls | **86** | Avg **`2.15`** MCP calls / intent (`81` + `5`) |
| Gemini API calls | **136** | `126` (S1 `126/125`) + `10` (S2 `10/20`) |
| Latency (avg / median / P95) | **12.63 s / 11.26 s / 23.89 s** | `12,625.01 / 11,262.49 / 23,893.20 ms` (`n=40`, linear interp) |
| Total tokens | **357,920** | `350,413` in / `7,507` out |
| Actual billed inference cost | **Unverified** | `$0.00` reported on Google AI Studio free tier (billing API not queried) |
| Est. equivalent paid inference | **$0.1239** | Estimate only (`$0.30/1M` in, `$2.50/1M` out; not billed) |
| Hosting cost | **$0.00/month** | Vercel + 2 Render Free + Neon Free (separate from inference) |

### Historical Comparison (Earlier Milestones — Kept Strictly Separate)

| Run / Milestone | Passed / Failed / Incomplete | Tool Selection | MCP Calls (avg) | Gemini Calls | Avg / Med / P95 Latency | Total Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| Phase 7 local M6 baseline (`evals/reports/summary.md`) | `37 / 3 / 0` (`92.50%`) | `39/40` (`97.50%`) | Not tracked separately | `150` | `30.08 / 26.82 / 54.74 s` | `384,875` |
| Phase 8 live (`40c483f`) | `38 / 2 / 0` (`95.00%`) | `40/40` (`100.00%`) | `94` (`2.35`) | `132` | `10.60 / 9.91 / 21.67 s` | `323,546` |
| Phase 9 initial live (`80b3c44`) | `38 / 2 / 0` (`95.00%`) | `40/40` (`100.00%`) | `99` (`2.48`) | `137` | `18.70 / 14.23 / 40.08 s` | `404,143` |
| Phase 9 final uninterrupted (`0bc1aa8`) | `37 / 1 / 2` (`92.50%`; `97.37%` done) | `37/40` (`37/38` done) | `82` (`2.05`) | `120` | `18.30 / 14.40 / 42.90 s` | `348,277` |
| Day 4 original (`362b8ae`) | `34 / 2 / 4` (`85.00%`; `94.44%` done) | — | `94` (`2.61`) | `124 / 125` | `12.68 / 10.55 / 29.09 s` | `333,651` |
| Day 4 Phase 4B/4C (`0ba12da`) | `36 / 0 / 4` replay; `9/9` live | — | — | `35 / 40` *(Ph 4C)* | — | `83,903` *(Ph 4C)* |
| **Day 5 resumed 2-session (`2c26577`, latest)** | **`40 / 0 / 0` (`100.00%`)** | **`40/40` (`100.00%`)** | **`86` (`2.15`)** | **`136` (`126+10`)** | **`12.63 / 11.26 / 23.89 s`** | **`357,920`** |

---

## Key Assumptions

1. **Pricing & Budgets:** Uses exact original dataset `Dish.price` values with `Decimal` (`ROUND_HALF_UP`, 2 decimal places). Delivery fee and GST default to **`₹0.00`** (no arbitrary fees added). Effective budget = minimum of `profile.default_budget_inr`, persisted `cart.active_budget_inr`, and any request-level `max_budget_inr`; exceeding it is rejected with `400 BUDGET_EXCEEDED`.
2. **ETA Calculation:** Haversine distance × `1.3` urban road multiplier ÷ `20.0 km/h` courier speed + `5 min` handoff + `prep_minutes`. Falls back to dataset-derived city centroid when user coordinates are unset or browsing another city.
3. **Hard-Blocked Safety Constraints:** `veg`, `jain`, `eggetarian`, `nonveg` diets and profile/cart allergens cannot be weakened or overridden. Closed restaurants (`is_open: false`) are rejected (`409 RESTAURANT_CLOSED`). Eval tokens cannot weaken `diet` or remove `allergens`.
4. **Order Confirmations:** CSPRNG opaque tokens stored exclusively as SHA-256 hashes, 5-minute TTL, single-use, invalidated on any cart mutation or relevant profile update, row-locked (`SELECT ... FOR UPDATE`) against concurrent duplicates. Orders > ₹2,000 require a separate server-side `approve-high-value` call issuing a distinct approval receipt.
5. **Order Lifecycle Simulator:** Restart-safe transitions derived deterministically from persistent `placed_at`: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, plus `CANCELLED` (allowed only from `PLACED` and `ACCEPTED`).
6. **Dataset Anomalies Preserved:** `spice_level` `0`–`5` (430 zero-spice dishes), 739 duplicate `(restaurant_id, name)` pairs keyed by exact ID, 9 closed restaurants, and 8 untrusted prompt-injection restaurant descriptions flagged by `backend/app/guardrails/safety.py`.

---

## AI Usage Log

In line with competition transparency expectations, here is an honest summary of how AI tools were used while building and operating **Twiggy Genie**:

| Tool | Role | Concrete Usage | Verification & Limits |
| --- | --- | --- | --- |
| **ChatGPT** | External review & planning support | Used by the developer to structure milestone prompts, review competition checklists, and audit requirements/documentation consistency between phases. | Final architecture decisions, Git push/deploy approvals, manual browser tests, and competition submission remain human-controlled. |
| **Antigravity** | Agentic AI coding assistant (IDE) | Assisted with scaffolding, implementing, refactoring, and debugging backend, MCP server, agent orchestration, frontend, tests, CI workflows, evaluation scripts, and docs; executed local/remote test commands, secret scans, and Playwright checks inside developer-approved milestones. | Every code change was gated by automated unit/CI tests, security scans, and explicit developer approval before pushing/deploying. Does not guarantee defect-free code. |
| **Google Gemini (`gemini-3.5-flash-lite`)** | Runtime AI model inside Twiggy Genie | Powers natural-language intent understanding, multilingual English/Hindi/Hinglish replies, and MCP tool-call selection via the official `google-genai` SDK (free tier). | Never writes directly to PostgreSQL; bounded by deterministic code-level guardrails, MCP auth/isolation, `GeminiRateLimiter`, and human consent turns. Never stores/trains on raw voice audio in app storage. |
