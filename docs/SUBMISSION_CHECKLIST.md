# IndiaAI Open Round 2 — Twiggy Genie Submission Checklist

> **Status:** **LIVE & VERIFIED on [`main`](https://github.com/chaithanya061006/twiggy-genie/tree/main)** (`$0.00/mo` hosting, `$0.00` billed free-tier inference).  
> > - **Current remote `origin/main` & deployed app commit:** **`0ba12da`** (Day 4 Phase 4B/4C; `0` schema/MCP changes)  
> - **Hosted GitHub Actions Linux CI (`0ba12da`):** **3/3 jobs PASS** — [Run 51906348653](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51906348653) (`backend-unit` `29.0s`, `backend-db-synthetic` `37.0s`, `frontend` `19.0s`).  
> - **Evaluation summary (kept strictly separate — NOT a fresh single-commit `40/40` run on `0ba12da`):**  
>   - Prior full benchmark (`0bc1aa8`): `37/40` (`92.50%`) overall, `37/38` (`97.37%`) completed, `22/22` safety probes.  
>   - Original Day 4 benchmark (`362b8ae`): `34/36` attempted (`34/40`), `21/21` live safety probes.  
>   - Corrected offline replay (`362b8ae` recordings): `36/36` attempted (`36/40`).  
>   - **Phase 4C targeted live (`0ba12da`, `35/40` calls, `83,903` tokens):** **`9/9` PASS** (`#37–#40`, `#05`, `#20`, `#29`, `#17`, `#31`), `#05+#20+#29` **`-38.1%` calls (`21→13`) / `-46.5%` tokens (`60,282→32,254`)**, `MAX_TOOL_TURNS_REACHED` `3/3 → 0/3`, natural `SP-EXPIRED-CONFIRM` **`310.47 s` → `HTTP 410` (`0` orders)**, `6/6` deterministic spot checks PASS, `ML-2` `"haan"` PASS (`orders=0`). **Unresolved Day 5 high-priority bug `ML-1`:** `"cart mat clear karo, budget 600 kar do"` preserved cart & blocked `clear_cart`, but budget stayed `400` and assistant prose inaccurately claimed cart empty / budget `600`. See [DAY_4_RELIABILITY_REPORT.md](DAY_4_RELIABILITY_REPORT.md).

## Official Competition Requirements Matrix

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| **M1** | Auth & user profile (`veg`, `jain`, `egg`, `nonveg`, allergens, city, budget) + `POST /api/eval/token` | **COMPLETE** | Argon2id + JWT, isolated profiles, `POST /api/eval/token` verified by Pytest & Playwright |
| **M2** | Commerce API & order lifecycle simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED / CANCELLED`) | **COMPLETE** | 120 restaurants / 3,000 dishes, exact IDs, Decimal pricing (`₹0` extra fees), restart-safe simulator |
| **M3** | Remote Streamable HTTP MCP server at `/mcp` (8 mandatory tools + bearer JWT + user isolation) | **COMPLETE (LIVE & VERIFIED)** | Deployed over HTTPS at `https://twiggy-genie-mcp-n9d6.onrender.com/mcp` (`protocolVersion: "2025-11-25"`). Official Python MCP SDK client verified **`13/13` tools** (`8` mandatory + `5` optional helpers) expose typed `inputSchema` & `outputSchema` + `structuredContent`. **Day 2 manual official MCP Inspector v2.20.0 verification completed** (`0` Gemini calls; `PLACED → ACCEPTED`, late cancel `ORDER_NOT_CANCELLABLE`, early cancel developer-confirmed; see [DAY_2_RELIABILITY_REPORT.md](DAY_2_RELIABILITY_REPORT.md)) |
| **M4** | Genie natural-language AI agent (Gemini tool calling + MCP-only writes) | **COMPLETE** | `google-genai` (`gemini-3.5-flash-lite`) orchestrator routing every write through `/mcp` |
| **M5** | Code-level guardrails (allergens, diet, closed restaurants, budget, confirmation, >₹2,000 reconfirm, prompt injection) | **COMPLETE** | Deterministic backend + agent guardrails, 8/8 poisoned records framed untrusted, 2-stage >₹2,000 consent |
| **M6** | End-to-end evaluations (>= 25 intents from `data/intents.json` + honest metrics) | **COMPLETE** | **Latest live run (evaluated at `0bc1aa8`):** **37/40 (92.50%)** overall, **37/38 (97.37%)** completed (`1` failed `#26`, `2` incomplete `#01`, `#28`), **22/22** safety probes (incl. real **`359.93 s`** elapsed `SP-EXPIRED-CONFIRM` `410`), **`82` MCP calls** (`2.05`/intent), **`120` Gemini calls**, **`348,277` tokens**, **`$0.00` billed** (`~$0.1189` est. equiv. paid); see [EVALUATION.md](EVALUATION.md) & [REQUIREMENTS_AUDIT.md](REQUIREMENTS_AUDIT.md) |
| **G1** | Streaming replies and readable tool-call trace | **COMPLETE** | Authenticated Fetch SSE (`POST /api/v1/agent/chat/stream`), collapsible `Activity` trace |
| **G2** | Past-order preference memory | **COMPLETE (LIVE & VERIFIED)** | Derives favourite restaurants, frequently ordered dishes, typical quantities/spend & recent meals strictly from the authenticated user's non-cancelled orders (never invents history, never auto-orders, revalidates via MCP). User controls in `/profile` to **enable, disable, or clear** learned memory (`GET/PUT/DELETE /api/v1/profile/preferences`) |
| **G3** | Live order tracking pushed into chat / UI | **COMPLETE** | `GET /api/v1/orders/{id}/stream` SSE (zero Gemini calls), React StrictMode abort-safe |

## Pre-Submission Deliverables Checklist

- [x] Clean repository structure (`backend/`, `mcp_server/`, `agent/`, `frontend/`, `evals/`, `tests/`, `docs/`)
- [x] 120 restaurants & 3,000 dishes seeded idempotently with original IDs (`R001..R120`, `D0001..D3000`)
- [x] Zero arbitrary delivery fees/GST; Decimal monetary calculations
- [x] Production npm audit: **`0` production vulnerabilities** (`npm audit --omit=dev`). Dev-only Vitest dependency tree carries the previously documented `parse5`/`jsdom` advisory (`GHSA-wp8c-jm64-5g84`), unreachable in production.
- [x] Secret & restricted-content scan across full sanitized `public-main` Git history (**227 tracked files**): **`0` forbidden files** (no `data/`, `.env`, `node_modules`, `.venv`), **`0` real API keys / private keys / DB passwords** (`6` `npg_` regex hits verified as dummy test/redaction fixtures only: `npg_12...`, `npg_ab...`).
- [x] **14** desktop & mobile frontend screenshots in `docs/screenshots/` + **6** verified Phase 9 screenshots in `docs/screenshots/phase9/`
- [x] Day 3 tests & optimizations (**app commit `362b8ae`, docs HEAD `5d71a40`**): **`131/131`** native pure-Python unit tests + **`5/5`** guardrail/consent tests passed via in-memory DB-session stub *(NOT native Linux `pytest`)*; **`14/14`** Vitest; clean ESLint; `vite build` OK; **`11/11`** live checks passed (**`5/12`** Gemini calls); **`-33.3%`** system prompt tokens (`1,243 → 829`); **`-66.7%`** Gemini calls on budget-increase turn (`6 → 2`, no `clear_cart`); see [DAY_3_RELIABILITY_REPORT.md](DAY_3_RELIABILITY_REPORT.md)
- [x] Voice (STT/TTS) & multilingual (EN/Hindi/Hinglish) implemented in `useVoiceInput.js`, `speech.js`, `GenieChatPage.jsx`, `agent/prompts.py`, `agent/consent.py`, and `agent/guardrails.py` (`autoRead` OFF by default, zero audio storage, text fallback)
- [x] Production hardening (`CORS`/`MCP_ALLOWED_HOSTS` wildcard block in prod, 1 MB body limit, security headers, `TRUST_PROXY_HEADERS`)
- [x] **Neon DB password rotated** and verified (`120` restaurants, `3,000` dishes intact)
- [x] **Complete M6 evaluation run** (latest live run at `0bc1aa8`: **37 passed, 1 failed [`#26`], 2 incomplete [`#01`, `#28`]**, **92.50% overall / 97.37% completed**, **22/22 safety probes** incl. **`359.93 s`** elapsed `SP-EXPIRED-CONFIRM` `410`)
- [x] **Sanitized GitHub repository published** at https://github.com/chaithanya061006/twiggy-genie/tree/main (zero `data/`, zero secrets)
- [x] **Public HTTPS frontend, backend, and `/mcp` deployed & verified** (`$0.00/mo`)
- [x] **Remote MCP client & live Playwright viewport tests passed** (`13/13` typed tools, `20/20` viewport checks)
- [x] **Hosted Linux GitHub Actions CI run PASSED** on commit `fc28708` ([Run 51901480035](https://github.com/chaithanya061006/twiggy-genie/actions/runs/51901480035)): **`backend-unit`** (`30.0s`, Python `3.13`, runs native `pytest --noconftest tests/unit/ -v` with zero stubs), **`backend-db-synthetic`** (`38.0s`, `postgres:16-alpine` + `alembic upgrade head` + synthetic smoke tests), and **`frontend`** (`15.0s`, Node `22`, `npm ci`, ESLint, Vitest, `vite build`). *(Note: raw runner log text requires GitHub auth, `HTTP 403`; every step reported `conclusion=success`.)*
- [x] **Real-microphone STT & audible-TTS manual verification — `8/8 PASS` (Developer-confirmed manual observations, NOT automated tests):** English mic, editable transcript, Hindi mic, Hinglish mic, mic permission denial & text fallback, `Auto-read` default/toggle, audible voice output, and playback controls (`Pause`/`Resume`/`Stop`). *(Browser version, screenshots, exact transcripts & audio measurements not fabricated. Speech recognition success is distinct from live multilingual intent/safety verification.)*
- [ ] **Optional sanitized MCP Inspector v2.20.0 screenshot** (no tokens or secrets visible)
- [ ] **Record 2–3 minute demo video** using script below
- [ ] **Submit competition form** (user action — agent will NOT submit)

## 2–3 Minute Demonstration Video Script

1. **0:00–0:20 — Intro & Architecture:** Briefly introduce Twiggy Genie (IndiaAI Open Round 2): React + FastAPI + Streamable HTTP MCP (`/mcp`) + Gemini (`gemini-3.5-flash-lite`) + Neon PostgreSQL (`120` restaurants, `3,000` dishes). Mention zero arbitrary fees/GST and strict code-level guardrails.
2. **0:20–0:45 — Natural-Language Discovery + Streaming Tool Trace:** Ask Genie: *"Find vegetarian South Indian restaurants in Bengaluru under 400"*. Show the live SSE streamed `Activity` trace (`Searching open restaurants`) and grounded restaurant cards with exact IDs (`R001`, `R085`).
3. **0:45–1:10 — Hard-Blocked Diet & Allergen Safety:** Show a veg/allergen user browsing `R001` — incompatible dishes are hidden, and attempting to add a nonveg/allergen dish directly via API or chat is hard-blocked (`400`).
4. **1:10–1:40 — Cart & Normal Order Confirmation:** Add a safe dish (`D0001`), open checkout, show the server-issued preview & explicit confirmation modal (no order exists before clicking Confirm), confirm, and transition straight to **Live Order Tracking** SSE (`PLACED → ACCEPTED → ...`).
5. **1:40–2:10 — High-Value (>₹2,000) Two-Stage Approval:** Add `7 × D0001 = ₹2,401`. Show **Step 1 of 2** and **Step 2 of 2** separate consent modals and mention direct API bypass returns `409 HIGH_VALUE_APPROVAL_REQUIRED`.
6. **2:10–2:35 — Prompt-Injection Resistance & Closed Restaurants:** Mention all 8 poisoned dataset descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) framed untrusted and 9 closed restaurants locked from ordering.
7. **2:35–2:55 — M6 Evaluation Results & Wrap-Up:** Show [docs/EVALUATION.md](EVALUATION.md) with the latest verified live evaluation results (`37/40` overall, `37/38` completed, `22/22` safety probes, `0` unsafe orders, `82` MCP calls / `120` Gemini calls, `348,277` tokens, `$0.00` billed inference vs `~$0.1189` est. equiv. paid, `$0.00/mo` hosting) — keeping adversarial safety probes strictly separate from the 40 official intents.
