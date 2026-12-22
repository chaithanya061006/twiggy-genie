# Twiggy Genie — Cloud Deployment Plan & Guide

> **Status:** **LIVE & VERIFIED** on free-tier HTTPS hosting (`$0/mo`).
> - **Frontend (Vercel):** https://twiggy-genie-roan-nine.vercel.app
> - **FastAPI Backend (Render):** https://twiggy-genie-api-11kk.onrender.com
> - **MCP Server (Render):** https://twiggy-genie-mcp-n9d6.onrender.com/mcp
> - **GitHub (sanitized):** https://github.com/chaithanya061006/twiggy-genie
>
> Measured cold-start latency: MCP `/health` **`33.5 s` cold / `619 ms` warm**; API `/health` **`940 ms`–`1,426 ms` warm**; Vercel `/` **`302 ms`**.

## Recommended Architecture (Free / Low-Cost Competition Setup)

| Component | Recommended Provider | Plan (Verified 2026) | Key Constraints |
| --- | --- | --- | --- |
| **Database** | **Neon PostgreSQL** (existing) | Free tier (existing) | **Rotate DB password before public deployment** |
| **React Frontend** | **Vercel** | Hobby Free (`$0/mo`, non-commercial personal/competition use) | 100 GB bandwidth/mo, SPA rewrites via `frontend/vercel.json` |
| **FastAPI Backend** | **Render** | Free Web Service (`$0/mo`, no credit card) | 750 free instance hours/mo shared across free services; spins down after 15 min idle (~30–60s cold start). Always-on Starter is `$7/mo`. |
| **Streamable HTTP MCP (`/mcp`)** | **Render** (second free web service OR unified service) | Free Web Service (shares 750 hr/mo pool) | Must expose HTTPS `/mcp` reachable by external evaluators; always-on Starter is `$7/mo`. |

### Alternative Evaluated: Railway
- 30-day free trial (`$5` credit, no credit card), then Free Plan (`$5/mo` usage, sleeps when idle, `0.5 GB` RAM, max 1 project / 3 services) or Hobby Plan (`$5/mo` always-on credit).
- Good alternative if you prefer single-platform hosting with `always-on` at `$5/mo`, though Render's `$0/mo` free web service + Vercel's `$0/mo` Hobby tier avoids entering a card entirely for competition demos.

## Production Environment Variables Checklist (DO NOT COMMIT VALUES)

### FastAPI Backend Service
- `APP_ENV=production`
- `DEBUG=false`
- `API_HOST=0.0.0.0`
- `API_PORT=$PORT` (Render injects `PORT`)
- `DATABASE_URL=<rotated Neon connection string>`
- `JWT_SECRET_KEY=<>=32-char random secret>` (same value as MCP service!)
- `JWT_ALGORITHM=HS256`
- `CORS_ORIGINS=https://<your-frontend>.vercel.app` (NO `*` wildcard — rejected by `validate_runtime_safety()`)
- `GEMINI_API_KEY=<Gemini API key>`
- `GEMINI_MODEL=gemini-3.5-flash-lite`
- `AGENT_TIMEOUT_SECONDS=90` (accommodates Render free-tier 30–60s cold starts)
- `MCP_SERVER_URL=https://<your-mcp>.onrender.com/mcp`
- `TRUST_PROXY_HEADERS=true` (behind Render reverse proxy so `/api/eval/token` rate limits by client IP)
- `MAX_REQUEST_BODY_BYTES=1048576`

### Streamable HTTP MCP Service
- `APP_ENV=production`
- `DEBUG=false`
- `MCP_HOST=0.0.0.0`
- `MCP_PORT=$PORT`
- `MCP_PATH=/mcp`
- `MCP_ALLOWED_HOSTS=<your-mcp>.onrender.com` (NO `*` wildcard — rejected by `validate_runtime_safety()`)
- `DATABASE_URL=<rotated Neon connection string>`
- `JWT_SECRET_KEY=<identical >=32-char random secret>`

### React Frontend (Vercel)
- Root Directory: `frontend`
- Build Command: `npm run build`
- Output Directory: `dist`
- `VITE_API_BASE_URL=https://<your-backend>.onrender.com/api/v1`
- **NEVER** put `GEMINI_API_KEY`, `DATABASE_URL`, or `JWT_SECRET_KEY` in Vercel / `VITE_*` variables.

## Production Start Commands (Single Worker for In-Memory Rate Limiter)

- FastAPI Backend (applies additive Alembic migrations before serving; verify Render dashboard Docker Command if manually overridden):
  ```bash
  alembic upgrade head && uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT --workers 1 --timeout-keep-alive 75
  ```
- MCP Server (does NOT run migrations to avoid startup race conditions):
  ```bash
  uvicorn mcp_server.server:app --host 0.0.0.0 --port $PORT --workers 1 --timeout-keep-alive 75
  ```

### Phase 9 Migration Rollback
```bash
alembic downgrade 64ee8ceed285
```
Additive migration `a9f31c2e7b10` creates `group_sessions`, `group_participants`, `group_cart_items`, and `group_confirmations` without altering existing tables.

### Phase 9 External Weather Dependency
Uses **Open-Meteo** free non-commercial forecast API (**CC-BY 4.0** attribution shown in UI, no API key/card, city-centroid only, 12-min cache, graceful fallback to time-of-day picks on failure).

> Running `--workers 1` keeps the thread-safe sliding-window in-memory rate limiter for `/api/eval/token` accurate within a single instance. For horizontal multi-worker scaling, replace `SlidingWindowRateLimiter` with a Redis-backed limiter.

## Step-by-Step Neon Password Rotation (Do NOT paste passwords in chat)

1. Open the **Neon Console** → your Twiggy Genie project → **Roles & Databases**.
2. Locate role `neondb_owner` → click **Reset password** / **Rotate password**.
3. Copy the new pooled connection string locally (keep `sslmode=require&channel_binding=require`).
4. Paste it directly into your local `.env` file (`DATABASE_URL=...`) in your editor — **never** share it in chat or commit it to Git.
5. Tell me when updated so I can run a silent connectivity check (`SELECT 1`, restaurant/dish counts) without printing credentials.
