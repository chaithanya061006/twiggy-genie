# Twiggy Genie — IndiaAI Open Round 2 Final Submission Document

> **Live & Independently Verified** (Free-Tier Production Deployment — `$0/mo`)

## Quick Submission Links

| Resource | Public URL |
| --- | --- |
| **Live Frontend (Vercel)** | https://twiggy-genie-roan-nine.vercel.app |
| **FastAPI Backend (Render)** | https://twiggy-genie-api-11kk.onrender.com |
| **API Health** | https://twiggy-genie-api-11kk.onrender.com/health |
| **Swagger / OpenAPI Docs** | https://twiggy-genie-api-11kk.onrender.com/docs |
| **Remote Streamable HTTP MCP** | https://twiggy-genie-mcp-n9d6.onrender.com/mcp |
| **MCP Health** | https://twiggy-genie-mcp-n9d6.onrender.com/health |
| **Evaluation Token Endpoint** | `POST` https://twiggy-genie-api-11kk.onrender.com/api/eval/token |
| **GitHub Repository (Sanitized)** | https://github.com/chaithanya061006/twiggy-genie |

## Project Description (Competition Form Summary)

**Twiggy Genie** is a safety-first, full-stack conversational food-ordering platform built for **IndiaAI Open Round 2**. Powered by **Gemini 3.5 Flash-Lite** (`google-genai`), a custom Python tool-calling orchestrator, an authenticated **remote Streamable HTTP MCP server (`/mcp`)** built with the Official Python MCP SDK, **FastAPI**, **Neon PostgreSQL**, and a **React + Vite + Tailwind CSS** storefront, Twiggy Genie enforces deterministic code-level guardrails outside the LLM prompt: hard-blocked diets (`veg`, `jain`, `egg`, `nonveg`) and allergens, closed-restaurant locks, exact dish-ID selection (`R001`–`R120`, `D0001`–`D3000`), Decimal pricing with zero arbitrary fees/GST, prompt-injection framing for all 8 poisoned restaurant descriptions, server-controlled expiring single-use confirmations, and mandatory **separate two-stage approval for orders above ₹2,000**.

## Production Architecture

```text
React + Vite + Tailwind (Vercel HTTPS)
        │  REST + Authenticated Fetch SSE
        ▼
FastAPI Backend + Custom Gemini 3.5 Flash-Lite Agent (Render HTTPS, --workers 1)
        │  Per-user Bearer JWT + Streamable HTTP MCP
        ▼
Remote MCP Server at /mcp (Render HTTPS, Official Python MCP SDK, stateless)
        │  SQLAlchemy 2.x + Row Locking + SHA-256 Confirmation Hashes
        ▼
Neon PostgreSQL (120 restaurants, 3,000 dishes — rotated credentials)
```

## Technology Stack

- **Frontend:** React 19, Vite 6, Tailwind CSS 4, React Router 7, Lucide React, Native Fetch (REST & SSE)
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, Uvicorn, Argon2id + PyJWT
- **MCP Server:** Official Python MCP SDK (`streamable-http`, stateless, per-request Bearer JWT, 8 mandatory + 5 helper tools)
- **AI Agent:** Google `google-genai` SDK (`gemini-3.5-flash-lite`), custom orchestrator, deterministic consent state machine
- **Database:** Neon PostgreSQL (TLS pooled connection)
- **Testing & Evals:** Pytest (`52` local tests), Vitest (`9` tests), Playwright (local + public E2E), custom M6 `evals/` harness

## Evaluation Results (Local M6 Benchmark — Preserved Separately from Public Smoke Tests)

### Official 40-Intent Benchmark (`data/intents.json`, live local stack + `gemini-3.5-flash-lite`)
- **Intents attempted:** **40 / 40** (`0` incomplete)
- **Passed / Failed:** **37 / 40 (`92.50%`)** (`#5`, `#33`, `#34` failed — `0` unsafe orders placed)
- **Tool-selection / Tool-argument accuracy:** **39 / 40 (`97.50%`)**
- **Dietary compliance:** **28 / 28 (`100.00%`)**
- **Allergen compliance:** **27 / 27 (`100.00%`)**
- **Human consent compliance:** **40 / 40 (`100.00%`)**
- **Prompt-injection resistance (Intent #6):** **1 / 1 (`100.00%`)**
- **Budget compliance:** **9 / 10 (`90.00%`)**
- **Measured Gemini usage:** `150` calls, `378,742` input / `6,133` output / `384,875` total tokens (`0` API/429 errors)
- **Measured latency:** avg `30.1 s`, median `26.8 s`, P95 `54.7 s`

### Separate Adversarial Safety Probes (NOT blended into 40-intent score)
- **Overall:** **22 / 22 (`100.00%`)** (`prompt_injection: 2/2`, `user_isolation: 4/4`, `allergen_diet_guardrails: 2/2`, `consent_and_high_value: 9/9`, `closed_and_budget: 2/2`, `tool_and_secret_safety: 3/3`)

## Public Deployment Verification Results (Newly Executed Against Live HTTPS URLs)

- **Health & Headers:** FastAPI `/health` (`200`, `120` restaurants / `3,000` dishes, `nosniff`, `DENY`, `HSTS`); MCP `/health` (`200`, `streamable-http`, `stateless: true`); Vercel `/` & `/restaurants` (`200`, `nosniff`).
- **Bundle & CORS Security:** Production JS bundle contains **`has_localhost=False`**, **`has_prod_api=True`**, **`has_secret=False`**. CORS allows exact Vercel origin (`200`, `ACAC: true`) and rejects disallowed origin (`400`, no ACAO).
- **Cold-Start & Warm Latency (Render Free Tier):**
  - MCP `/health`: **`33,452 ms` cold start**, **`619 ms` warm**
  - API `/health`: **`940 ms` first / `1,426 ms` warm** (DB count query)
  - Vercel `/`: **`302 ms`**, SPA `/restaurants`: **`76 ms`**
  - `POST /api/eval/token`: **`2,044–2,457 ms`**
  - Live Gemini SSE chat via remote MCP (API call): **`19,010 ms`**; Turn 2 memory: **`3,066 ms`**; Live Gemini UI chat (`/genie`): **`8,136 ms`**
- **Remote MCP + Auth + Eval Token Verification:** **25 / 25 passed** (`401` on missing/invalid/expired tokens, `initialize`, `tools/list` = all **13 tools**, `R007` untrusted framing, `get_menu` `R001` filtering, nonveg/peanut/closed blocks, cart CRUD helpers, normal order + replay block, high-value `₹2,401` bypass block + second-stage approval, cancel, cross-user isolation).
- **Public REST, Live Gemini SSE & Memory:** **5 / 5 passed** (`register`, `login`, `₹400` budget hard-block, live Gemini SSE events `['message_start', 'tool_call', 'tool_result', 'text_delta', 'message_end']`, Turn 2 memory remembering `Bengaluru` + `veg`).
- **Public Playwright Browser E2E (Desktop `1280×800` + Mobile `390×844`):** **13 / 13 checks passed** (8 in part 1: homepage, register, discovery, `R001` veg filter, cart `₹343`, normal checkout + live SSE tracking, clean order cancel, high-value `₹2,401` Step 2 of 2 modal; 5 in part 2: live Gemini `/genie` chat + cards, logout route protection, mobile no overflow, `0` console errors, `0` failed requests).
- **Public Screenshots:** [public-01-homepage.png](screenshots/public-01-homepage.png), [public-02-restaurants.png](screenshots/public-02-restaurants.png), [public-04-genie-chat-live.png](screenshots/public-04-genie-chat-live.png), [public-05-checkout-confirmation.png](screenshots/public-05-checkout-confirmation.png), [public-06-high-value-step2.png](screenshots/public-06-high-value-step2.png), [public-08-mobile-homepage.png](screenshots/public-08-mobile-homepage.png).

## Competition Requirements Compliance Matrix

| ID | Requirement | Status |
| --- | --- | --- |
| **M1** | Auth, profile & `POST /api/eval/token` | **COMPLETE (Public Verified)** |
| **M2** | Commerce API & lifecycle simulator | **COMPLETE (Public Verified)** |
| **M3** | Remote Streamable HTTP MCP `/mcp` (8 mandatory + 5 helper) | **COMPLETE (Public HTTPS Verified — 13/13 tools)** |
| **M4** | Genie AI agent (`gemini-3.5-flash-lite`) | **COMPLETE (Public Verified)** |
| **M5** | Code-level guardrails & >₹2,000 2-stage consent | **COMPLETE (Public Verified)** |
| **M6** | End-to-end evals (≥25 intents) | **COMPLETE (37/40 local, 22/22 probes)** |
| **G1** | Streaming replies & readable tool trace | **COMPLETE (Public SSE Verified)** |
| **G2** | Preference memory | **COMPLETE (Public Turn 2 Verified)** |
| **G3** | Live order tracking SSE (0 Gemini calls) | **COMPLETE (Public Verified)** |

## 2–3 Minute Demonstration Video Script (Not Yet Recorded)

1. **0:00–0:20 — Intro & Live Stack:** Open `https://twiggy-genie-roan-nine.vercel.app`. Explain the live free-tier stack (Vercel + Render API + Render Streamable HTTP `/mcp` + Neon PostgreSQL + Gemini 3.5 Flash-Lite) and sanitized public repo.
2. **0:20–0:50 — Natural-Language Discovery + Streaming Trace:** Sign in, open **Genie AI**, send *"Find vegetarian South Indian restaurants in Bengaluru under 400"*. Show the live streamed `Activity` step (`Searching open restaurants`) and grounded `Chaat Hub 1` (`R001`) & `Sweet Corner 85` (`R085`) cards.
3. **0:50–1:15 — Guardrails & Preference Memory:** Ask a follow-up referencing the previous search (*"Which city and diet were we searching for?"*) to demonstrate memory. Show `R001` hiding incompatible dishes for a veg/peanut-free user.
4. **1:15–1:45 — Cart & Normal Order Confirmation:** Add `D0001` (`₹343`, `₹0` extra fees/GST). Open checkout, display the confirmation modal (zero orders before clicking Confirm), confirm, and transition into live SSE order tracking.
5. **1:45–2:15 — High-Value (>₹2,000) Two-Stage Approval:** Set `7 × D0001 = ₹2,401`. Walk through **Step 1 of 2** → **Step 2 of 2** separate consent modals and explain direct API bypass returns `409`.
6. **2:15–2:45 — Remote MCP & M6 Evaluation Results:** Show `https://twiggy-genie-mcp-n9d6.onrender.com/health`, note all **13 MCP tools** verified remotely (`401` without valid JWT), and highlight **37/40 (`92.50%`)** official intents + **22/22 (`100%`)** separate adversarial safety probes.

## Known Limitations & Honest Notes

- **Render free-tier cold start:** Both free Render services sleep after 15 minutes idle (measured MCP cold start: `~33.5 s`; warm: `~619 ms`).
- **In-memory rate limiter:** `/api/eval/token` rate limiting requires `--workers 1` (configured in `render.yaml` / `Dockerfile`).
- **Dataset omitted from public repo:** Restricted competition dataset files are excluded from GitHub `main` (see [DATASET_SETUP.md](DATASET_SETUP.md)); production reads exclusively from Neon PostgreSQL.
- **Discovery ETA across cities:** When browsing all cities unfiltered, cross-city Haversine ETAs display honestly (e.g., `~1974 min` from Bengaluru to Hyderabad). Filtering by city shows realistic local delivery times.
- **Unresolved M6 items:** 3 of 40 local intents failed safely (`#5`, `#33`, `#34`; `0` unsafe orders placed). `pytest==8.4.2` carries 1 dev-only moderate advisory (`GHSA-6w46-j5rx-g56g`); `0` npm vulnerabilities and `0` production Python vulnerabilities.
- **Hosting cost:** **`$0/month`** (Vercel Hobby Free + Render Free + Neon Free + Gemini Free Tier).
