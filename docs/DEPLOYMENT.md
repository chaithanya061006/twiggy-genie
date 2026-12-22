# Twiggy Genie — Complete Deployment & Service Connections Guide

> **Status:** **LIVE & VERIFIED** on free-tier HTTPS hosting (**`$0.00/mo`**).  
> - **Frontend (Vercel):** https://twiggy-genie-roan-nine.vercel.app  
> - **FastAPI Backend (Render):** https://twiggy-genie-api-11kk.onrender.com (`/docs`, `/health`)  
> - **Remote Streamable HTTP MCP (Render):** https://twiggy-genie-mcp-n9d6.onrender.com/mcp (`/health`)  
> - **Evaluation Token Endpoint:** `POST https://twiggy-genie-api-11kk.onrender.com/api/eval/token`  
> - **GitHub Repository (sanitized):** https://github.com/chaithanya061006/twiggy-genie

---

## 1. End-to-End Architecture & Service Connections

```mermaid
flowchart LR
    U["User Browser (Chrome / Edge / Mobile)"]
    GH["GitHub (chaithanya061006/twiggy-genie, main)"]
    FE["Vercel — React + Vite + Tailwind CSS"]
    API["Render — FastAPI API + Gemini Agent (/app/start-api.sh)"]
    MCP["Render — Streamable HTTP MCP (/mcp, 13 tools)"]
    DB[("Neon PostgreSQL — 120 Restaurants, 3,000 Dishes")]
    LLM["Google AI Studio — Gemini 3.5 Flash-Lite"]
    WX1["Open-Meteo Weather (Primary, CC-BY 4.0)"]
    WX2["wttr.in Weather (Free Zero-Key Backup)"]
    INSP["MCP Inspector / External Evaluators"]

    GH -- "Auto-Deploy (frontend/)" --> FE
    GH -- "Auto-Deploy (Docker)" --> API
    GH -- "Auto-Deploy (Docker)" --> MCP

    U -- "HTTPS + Web Speech API (STT/TTS)" --> FE
    FE -- "REST + Fetch SSE (Bearer JWT, CORS)" --> API
    API -- "Streamable HTTP + Shared Bearer JWT" --> MCP
    API -- "Function Calling (GEMINI_API_KEY)" --> LLM
    API -- "SQLAlchemy + Alembic (TLS)" --> DB
    MCP -- "SQLAlchemy (TLS, per-user isolation)" --> DB
    API -- "City-Centroid Only (12-min cache)" --> WX1
    WX1 -. "On timeout / 429" .-> WX2
    INSP -- "HTTPS /mcp + Bearer JWT" --> MCP
    INSP -- "POST /api/eval/token" --> API
```

---

## 2. Hosting Stack & Free-Tier Limits

| Component | Provider | Plan | Auto-Deploy Trigger | Health Check |
| --- | --- | --- | --- | --- |
| **React Frontend** | Vercel (`twiggy-genie`) | Hobby Free (`$0/mo`) | Push to GitHub `main` (`frontend/`) | `GET /` (`200`) |
| **FastAPI Backend + Agent** | Render (`twiggy-genie-api`) | Free Web Service (`$0/mo`) | Push to GitHub `main` (`Dockerfile`) | `GET /health` (`200`) |
| **Streamable HTTP MCP** | Render (`twiggy-genie-mcp`) | Free Web Service (`$0/mo`) | Push to GitHub `main` (`Dockerfile`) | `GET /health` (`200`) |
| **PostgreSQL Database** | Neon (existing) | Free tier (`$0/mo`) | Persistent (never reset on deploy) | `SELECT 1` via API/MCP |
| **LLM Inference** | Google AI Studio | Free tier (`$0.00` billed) | API calls from `twiggy-genie-api` | `POST /api/v1/agent/chat` |
| **Weather Data** | Open-Meteo / `wttr.in` | Free, zero API key (`$0/mo`) | 12-min city-cached requests | `GET /api/v1/recommendations/combined` |

> **Free-tier cold starts:** Render Free services spin down after 15 minutes of inactivity (~30–60s first wake-up). The frontend displays a friendly wake-up banner after 5 seconds without generating artificial keep-alive traffic.

---

## 3. GitHub Automatic Deployments

### A. GitHub → Vercel (`twiggy-genie`)
- Repository: `https://github.com/chaithanya061006/twiggy-genie.git` (branch `main`)
- Root Directory: `frontend`
- Build Command: `npm run build`
- Output Directory: `dist`
- SPA Rewrite Rules: [frontend/vercel.json](../frontend/vercel.json)
- Required Vercel Environment Variable:
  - `VITE_API_BASE_URL=https://twiggy-genie-api-11kk.onrender.com/api/v1`
- **Security rule:** Never place `GEMINI_API_KEY`, `DATABASE_URL`, or `JWT_SECRET_KEY` in Vercel or any `VITE_*` variable.

### B. GitHub → Render (`twiggy-genie-api` & `twiggy-genie-mcp`)
- Both services build from the shared root [Dockerfile](../Dockerfile) (`python:3.13-slim`), configured in [render.yaml](../render.yaml).
- **`twiggy-genie-api` Docker Command:**
  ```text
  /app/start-api.sh
  ```
  Runs pure Unix-LF [start-api.sh](../start-api.sh) (enforced by `.gitattributes` and Dockerfile `sed + chmod +x`):
  1. `python -m alembic upgrade head` (applies additive migrations safely before serving)
  2. `exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --timeout-keep-alive 75`
- **`twiggy-genie-mcp` Docker Command** *(does NOT run migrations to avoid startup race conditions)*:
  ```text
  sh -c "uvicorn mcp_server.server:app --host 0.0.0.0 --port $PORT --workers 1 --timeout-keep-alive 75"
  ```
- `--workers 1` preserves accuracy of the in-memory sliding-window rate limiter on `POST /api/eval/token`.

---

## 4. Service-to-Service Connection Details

### React Frontend → FastAPI Backend
- Uses `VITE_API_BASE_URL` with native `fetch` (`frontend/src/api/client.js`) and authenticated Fetch-based SSE (`frontend/src/api/sse.js`).
- Backend explicitly allows only `CORS_ORIGINS=https://twiggy-genie-roan-nine.vercel.app` (no `*` wildcard; enforced by `validate_runtime_safety()`).

### FastAPI Backend & MCP Server → Neon PostgreSQL
- Both services connect via `DATABASE_URL` (pooled Neon URL, `sslmode=require&channel_binding=require`).
- `backend/app/core/config.py` normalizes `postgresql://` → `postgresql+psycopg://` automatically.
- Credential rotation was completed prior to public deployment; credentials are stored solely in Render environment variables and local ignored `.env`.

### Shared JWT Authentication (API ↔ MCP)
- Both `twiggy-genie-api` and `twiggy-genie-mcp` **must share the exact same `JWT_SECRET_KEY`** (`>= 32` random bytes) and `JWT_ALGORITHM=HS256`.
- Tokens minted by `/api/v1/auth/register`, `/api/v1/auth/login`, and `POST /api/eval/token` authenticate both REST endpoints and remote `/mcp` requests.
- `MCP_ALLOWED_HOSTS=twiggy-genie-mcp-n9d6.onrender.com` enforces DNS rebinding protection (no `*` wildcard in production).

### Gemini Agent → Google AI Studio & Remote MCP
- `agent/orchestrator.py` calls Google AI Studio (`GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`) with `automatic_function_calling` disabled.
- Every read and commerce mutation routes through `MCP_SERVER_URL=https://twiggy-genie-mcp-n9d6.onrender.com/mcp`, forwarding the user's exact Bearer JWT. The LLM can never supply or override `user_id`.

### Weather Integration (Open-Meteo Primary + `wttr.in` Backup)
- `backend/app/services/recommendations.py` sends **only rounded city-centroid coordinates** (or explicitly approved browser coordinates) — zero PII, zero API key.
- Primary: Open-Meteo (`https://api.open-meteo.com/v1/forecast`, CC-BY 4.0) with bounded retry.
- Free zero-key backup: `wttr.in` (`https://wttr.in/{lat},{lng}?format=j1`) when Render's shared egress IP hits timeouts/429s.
- 12-minute non-personal cache per city bucket; honest time-based fallback when both providers fail (never invents weather).

### SSE Streaming & Live Order/Group Tracking (Zero Gemini Calls)
- **Genie chat streaming:** `POST /api/v1/agent/chat/stream` (events: `message_start`, `tool_call`, `tool_result`, `text_delta`, `cart_updated`, `confirmation_required`, `order_placed`, `order_status`, `error`, `message_end`).
- **Live order tracking in chat:** `GET /api/v1/orders/{order_id}/stream` (polls DB state, pushes `order_status` transitions inline into chat feed with bounded exponential reconnect; `404` for cross-user access; zero Gemini calls).
- **Live group cart sync:** `GET /api/v1/groups/{group_id}/stream` (pushes `group_update` whenever `version` increments; zero Gemini calls).
- All SSE responses set `Cache-Control: no-cache`, `Connection: keep-alive`, and `X-Accel-Buffering: no`.

---

## 5. Production Environment Variables (Placeholders Only)

See [.env.example](../.env.example) for the full template.

| Variable | API | MCP | Vercel | Notes |
| --- | :---: | :---: | :---: | --- |
| `DATABASE_URL` | ✅ | ✅ | ❌ | Rotated Neon pooled URI (`sslmode=require`) |
| `JWT_SECRET_KEY` | ✅ | ✅ | ❌ | **Identical** >=32-byte random secret |
| `GEMINI_API_KEY` | ✅ | ❌ | ❌ | Google AI Studio key |
| `GEMINI_MODEL` | ✅ | ❌ | ❌ | `gemini-3.5-flash-lite` |
| `MCP_SERVER_URL` | ✅ | ❌ | ❌ | `https://twiggy-genie-mcp-n9d6.onrender.com/mcp` |
| `CORS_ORIGINS` | ✅ | ❌ | ❌ | `https://twiggy-genie-roan-nine.vercel.app` (no `*`) |
| `MCP_ALLOWED_HOSTS` | ❌ | ✅ | ❌ | `twiggy-genie-mcp-n9d6.onrender.com` (no `*`) |
| `APP_ENV=production` / `DEBUG=false` | ✅ | ✅ | ❌ | Enforces strict security checks |
| `TRUST_PROXY_HEADERS=true` | ✅ | ❌ | ❌ | Client-IP rate limiting behind Render proxy |
| `AGENT_TIMEOUT_SECONDS=90` | ✅ | ❌ | ❌ | Handles free-tier cold starts |
| `VITE_API_BASE_URL` | ❌ | ❌ | ✅ | `https://twiggy-genie-api-11kk.onrender.com/api/v1` |

---

## 6. Database Migrations & Rollback Procedures

Linear Alembic migration chain (zero destructive drops):
1. `92375b8b631d` — Initial Phase 2 schema (users, profiles, restaurants, dishes, carts, orders, confirmations)
2. `21f02b3efe98` — Phase 3 commerce, confirmations & lifecycle timestamps
3. `64ee8ceed285` — Phase 5 conversations & memory tables
4. `a9f31c2e7b10` — Phase 9 group ordering tables (`group_sessions`, `group_participants`, `group_cart_items`, `group_confirmations`)
5. `b4e2d9c1f033` — G2 past-order preference memory controls (`user_profiles.preference_memory_enabled`, `preference_memory_cleared_at`)

### Rollback Commands
- **Roll back G2 columns only:** `python -m alembic downgrade a9f31c2e7b10`
- **Roll back Phase 9 group tables + G2 columns:** `python -m alembic downgrade 64ee8ceed285`
- **Application rollback:** In Render Dashboard or Vercel Deployments, select any previous verified deployment commit (e.g., `80b3c44`, `40c483f`) and click **Rollback / Redeploy**. Never force-push `main`.

---

## 7. Connecting MCP Inspector (External Evaluators)

```bash
npx @modelcontextprotocol/inspector
```
1. Obtain a fresh evaluation token:
   ```bash
   curl -X POST https://twiggy-genie-api-11kk.onrender.com/api/eval/token \
     -H "Content-Type: application/json" \
     -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
   ```
2. In MCP Inspector select **Streamable HTTP** and URL `https://twiggy-genie-mcp-n9d6.onrender.com/mcp`.
3. Add header `Authorization: Bearer <token>` (never commit or screenshot the token).
4. Click **Connect → List Tools** to inspect all **8 mandatory + 5 helper tools** with typed `inputSchema` and `outputSchema`.

---

## 8. Local Development Setup

```powershell
# 1. Copy placeholder env file and fill locally
Copy-Item .env.example .env

# 2. Python venv + dependencies
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Apply migrations & seed local dataset (see docs/DATASET_SETUP.md)
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m backend.app.db.seed

# 4. Run all three services
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
.venv\Scripts\python.exe -m mcp_server.server
npm --prefix frontend run dev
```

*(Production builds exclude `data/`; Neon PostgreSQL holds the seeded 120 restaurants and 3,000 dishes.)*
