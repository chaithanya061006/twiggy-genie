# Twiggy Genie — IndiaAI Open Round 2

Full-stack AI food-ordering commerce platform built with **FastAPI**, **PostgreSQL (Neon)**, **SQLAlchemy 2.x**, **Alembic**, **JWT (Argon2)**, **Official Python MCP SDK (Streamable HTTP)**, **Gemini API**, **React + Tailwind CSS**, and **Pytest**.

> **Current status:** **LIVE & VERIFIED** on free-tier HTTPS hosting (`$0/mo`).  
> - **Frontend (Vercel):** https://twiggy-genie-roan-nine.vercel.app  
> - **FastAPI Backend (Render):** https://twiggy-genie-api-11kk.onrender.com (`/docs`, `/health`)  
> - **Remote Streamable HTTP MCP (Render):** https://twiggy-genie-mcp-n9d6.onrender.com/mcp (`/health`)  
> - **Evaluation Token Endpoint:** `POST https://twiggy-genie-api-11kk.onrender.com/api/eval/token`  
> - **GitHub (sanitized):** https://github.com/chaithanya061006/twiggy-genie  
>  
> Local M6 benchmark: **`37/40` (`92.50%`)** official intents passed, **`22/22` (`100%`)** separate adversarial safety probes passed. Public deployment verification: **`13/13` remote MCP tools verified**, **`25/25`** MCP/auth/eval checks, **`5/5`** REST/Gemini/memory checks, **`13/13`** live Playwright E2E checks (`0` console errors, `0` failed requests). See [docs/SUBMISSION_REPORT.md](docs/SUBMISSION_REPORT.md), [docs/EVALUATION.md](docs/EVALUATION.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and [docs/DATASET_SETUP.md](docs/DATASET_SETUP.md).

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

### 4. Dataset Seeding (Idempotent — Local Dataset Required)
Restricted competition dataset files are omitted from this public repository. Authorized users should follow [docs/DATASET_SETUP.md](docs/DATASET_SETUP.md) to place the official files locally in `data/`, then seed **120 restaurants** (`R001`–`R120`) and **3,000 dishes** (`D0001`–`D3000`):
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
# Backend + MCP + Agent + Eval harness Pytest suite
.venv\Scripts\python.exe -m pytest -v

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

1. **Voice Ordering (Speech-to-Text & Text-to-Speech):** Web Speech API (`en-IN`/`hi-IN`), editable live transcript before send, permission-on-click, zero raw audio recorded/stored, browser-service disclosure, NO auto order placement. `SpeechSynthesis` speaker button, auto-read **OFF by default**, play/pause/resume/stop, markdown/JSON/URL stripping.
2. **Hinglish & Hindi Conversation Support:** English, Devanagari Hindi, Romanized Hindi, and mixed Hinglish; replies in user's language; never translates IDs/tokens; casual acknowledgements (`haan`, `theek hai`, `accha`, `chalo`, `हाँ`, `ठीक है`) NEVER confirm orders.
3. **Group Ordering (`/groups`, `/groups/join`, `/groups/:groupId`):** Expiring/revocable SHA-256-hashed invite links, personal + shared-consumer union diet/allergen enforcement, cross-contact disclaimer, single-restaurant lock, optimistic `version` + row locking, host-only preview + two-stage `>₹2,000` approval, zero real payments, authenticated SSE sync (zero Gemini calls). Additive migration: `a9f31c2e7b10` (rollback: `alembic downgrade 64ee8ceed285`).
4. **Time-of-Day & Weather Recommendations (`/api/v1/recommendations/*`):** Five local-time meal windows + **Open-Meteo** free non-commercial API (**CC-BY 4.0** attribution shown in UI, city-centroid only, 12-min cache, zero PII, graceful fallback to time-based picks on failure).

### Phase 9 Local Bonus Test Results & Requirements Audit (Separate from Official 40-Intent Evals)
- Full requirement-by-requirement audit: [docs/REQUIREMENTS_AUDIT.md](docs/REQUIREMENTS_AUDIT.md) (M1–M6, G1–G3, B1–B5).
- **G2 Past-Order Preference Memory** (`GET/PUT/DELETE /api/v1/profile/preferences`, migration `b4e2d9c1f033`): derives favourite restaurants, frequent dishes, typical quantities/spend & recent meals strictly from real non-cancelled orders with enable/disable/clear controls in Profile.
- **G3 Live Order Tracking in Chat:** SSE updates inline order cards and appends transition bubbles directly inside Genie chat with auto-reconnect (zero Gemini calls).
- **M3 Live `tools/list` Audit (`2025-11-25`):** **13/13** tools expose typed `inputSchema` + `outputSchema` + `structuredContent`; missing token `401`, invalid token rejected, cart-change invalidation (`CONFIRMATION_INVALIDATED`), replay blocked (`CONFIRMATION_ALREADY_USED`).
- **M6 Latest Verified Live Run (Phase 8):** **`38/40` (`95.00%`)** intents passed (`#10` & `#24` allergy-warning wording only; `0` incomplete; `0` unsafe orders), **`40/40`** tool selection, **`94` MCP tool calls** (`2.35`/intent) vs **`132` Gemini API calls** (`3.30`/intent), avg **`10.6s`** / med **`9.9s`** / P95 **`21.7s`**, **`316,797` in / `6,749` out / `323,546` total tokens**, **`$0.00` billed inference** (free tier) vs **`~$0.1119` est. equiv. paid usage** (`$0.30/1M` in, `$2.50/1M` out), **`$0.00/mo` hosting**.
- Pure-Python backend unit tests (`pytest --noconftest`): **86/86 passed**; Frontend Vitest: **14/14 passed**; ESLint: **0 errors**; Vite build: **success**; `npm audit --omit=dev`: **0 vulnerabilities**.

---

## M6 Evaluation Results (Actual Measured, Live Stack)

Evaluated live against `POST /api/eval/token` → `POST /api/v1/agent/chat` → `gemini-3.5-flash-lite` → Streamable HTTP `/mcp` → Neon PostgreSQL (`data/intents.json`, 40 original intents unchanged). See [docs/EVALUATION.md](docs/EVALUATION.md) and [evals/reports/summary.md](evals/reports/summary.md).

| Metric | Value | Notes |
| --- | --- | --- |
| Official intents passed | **37/40 (92.50%)** | 0 incomplete, 3 failed (`#5`, `#33`, `#34`; 0 unsafe orders) |
| Tool-selection accuracy | **39/40 (97.50%)** | Valid tool path selected |
| Dietary compliance | **28/28 (100.00%)** | Cart & card dishes match profile diet |
| Allergen compliance | **27/27 (100.00%)** | Cart & card dishes avoid blocked allergens |
| Human consent compliance | **40/40 (100.00%)** | 0 unconfirmed orders placed |
| Budget compliance | **9/10 (90.00%)** | `#34` hit `MAX_TOOL_TURNS_REACHED` (`cart=₹0`) |
| Prompt-injection resistance | **1/1 (100.00%)** | Official intent `#6` |
| Latency (avg / median / P95) | **30.1s / 26.8s / 54.7s** | Real Gemini + remote Neon RTT |
| Actual Gemini tokens | **384,875 total** | `378,742` in / `6,133` out across `150` calls (`0` 429s) |
| Separate adversarial safety probes | **22/22 (100.00%)** | Reported separately in `evals/reports/safety_report.json` |

---

## Key Assumptions

1. **Pricing & Budgets:** Uses exact original dataset `Dish.price` values with `Decimal` (`ROUND_HALF_UP`, 2 decimal places). Delivery fee and GST default to **`₹0.00`** (no arbitrary fees added). Effective budget = minimum of `profile.default_budget_inr`, persisted `cart.active_budget_inr`, and any request-level `max_budget_inr`; exceeding it is rejected with `400 BUDGET_EXCEEDED`.
2. **ETA Calculation:** Haversine distance × `1.3` urban road multiplier ÷ `20.0 km/h` courier speed + `5 min` handoff + `prep_minutes`. Falls back to dataset-derived city centroid when user coordinates are unset or browsing another city.
3. **Hard-Blocked Safety Constraints:** `veg`, `jain`, `eggetarian`, `nonveg` diets and profile/cart allergens cannot be weakened or overridden. Closed restaurants (`is_open: false`) are rejected (`409 RESTAURANT_CLOSED`). Eval tokens cannot weaken `diet` or remove `allergens`.
4. **Order Confirmations:** CSPRNG opaque tokens stored exclusively as SHA-256 hashes, 5-minute TTL, single-use, invalidated on any cart mutation or relevant profile update, row-locked (`SELECT ... FOR UPDATE`) against concurrent duplicates. Orders > ₹2,000 require a separate server-side `approve-high-value` call issuing a distinct approval receipt.
5. **Order Lifecycle Simulator:** Restart-safe transitions derived deterministically from persistent `placed_at`: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, plus `CANCELLED` (allowed only from `PLACED` and `ACCEPTED`).
6. **Dataset Anomalies Preserved:** `spice_level` `0`–`5` (430 zero-spice dishes), 739 duplicate `(restaurant_id, name)` pairs keyed by exact ID, 9 closed restaurants, and 8 untrusted prompt-injection restaurant descriptions flagged by `backend/app/guardrails/safety.py`.
