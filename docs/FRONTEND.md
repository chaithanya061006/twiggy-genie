# Twiggy Genie — React Frontend (`docs/FRONTEND.md`)

**Stack:** React `19` · Vite `6` · Tailwind CSS `4` · React Router `7` · Lucide React · Vitest + Testing Library  
**Directory:** `frontend/`  
**Local URL:** `http://127.0.0.1:5173`

---

## 1. Environment Variables (`frontend/.env.example`)

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

> **Security:** Never place `GEMINI_API_KEY`, `DATABASE_URL`, or `JWT_SECRET_KEY` inside `frontend/.env` or any `VITE_*` variable — all `VITE_*` values are embedded in the browser bundle.

---

## 2. Exact Commands to Install, Test, Build & Run

```powershell
# Install dependencies
npm --prefix frontend install

# Start Vite dev server (http://127.0.0.1:5173)
npm --prefix frontend run dev

# Lint (ESLint)
npm --prefix frontend run lint

# Unit & component tests (Vitest)
npm --prefix frontend test

# Run Playwright E2E tests (isolated Chromium; requires :8000, :8001, :5173 running)
npx --prefix frontend playwright test --config=frontend/playwright.config.js

# Production build (outputs to frontend/dist/)
npm --prefix frontend run build
```

## 5. Browser Screenshots (`docs/screenshots/`)

Captured against the real running Vite + FastAPI + Streamable HTTP MCP + Neon PostgreSQL + live Gemini (`gemini-3.5-flash-lite`) stack in an isolated Playwright Chromium context:

- Desktop (`1280×800`): `01-homepage.png`, `02-login.png`, `03-register.png`, `04-restaurants.png`, `05-menu.png`, `06-genie-chat.png`, `07-streaming-tool-trace.png`, `08-cart.png`, `09-order-confirmation.png`, `10-high-value-confirmation.png`, `11-live-order-tracking.png`, `12-profile.png`
- Mobile (`390×844`): `13-mobile-homepage.png`, `14-mobile-genie-chat.png`

### Running All Three Services Locally (Windows PowerShell)
```powershell
# Terminal 1 — FastAPI Commerce API + Agent + Order SSE (port 8000)
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Streamable HTTP MCP Server (port 8001, /mcp)
.venv\Scripts\python.exe -m mcp_server.server

# Terminal 3 — React + Vite Frontend (port 5173)
npm --prefix frontend run dev
```

---

## 3. Application Routes

| Route | Auth Required | Component | Description |
| --- | --- | --- | --- |
| `/` | Public | `HomePage` | Hero, Twiggy Genie branding, 8 cuisine cards, suggested prompts (prefill only), live top-rated open restaurants |
| `/login` | Public | `LoginPage` | Argon2/JWT login with return-path redirect |
| `/register` | Public | `RegisterPage` | Account signup with city, address, diet (`veg`/`jain`/`eggetarian`/`nonveg`), allergens, default budget |
| `/restaurants` | Public | `RestaurantsPage` | Discovery across 120 restaurants: debounced search, city, cuisine, diet, allergens, price, rating, spice 0–5, ETA, sort, closed toggle |
| `/restaurants/:restaurantId` | Public | `MenuPage` | Exact dish IDs (`D0001`–`D3000`), spice meter, allergen pills, plain-text untrusted description note, closed-restaurant lock |
| `/genie` | Protected | `GenieChatPage` | Full streaming SSE chat workspace (`POST /api/v1/agent/chat/stream`), conversation sidebar, tool-call trace, cards, consent buttons, live order tracking badge |
| `/cart` | Protected | `CartPage` | Full-page cart CRUD (qty, remove, replace dish picker, clear), server-calculated pricing (`₹0` extra fees/GST default), budget indicator |
| `/checkout` | Protected | `CheckoutPage` | Preview order (`POST /api/v1/orders/preview`) + explicit **Confirm Order** modal + separate **High-Value > ₹2,000** approval modal |
| `/orders` | Protected | `OrdersPage` | Order history with status badges, simulated lifecycle link, cancel-with-confirmation modal |
| `/orders/:orderId/track` | Protected | `OrderTrackingPage` | Real-time SSE tracking (`GET /api/v1/orders/{id}/stream`) with simulated stepper & zero Gemini calls |
| `/profile` | Protected | `ProfilePage` | Profile & safety guardrail editor (respects locked eval-user diet/allergens) |
| `*` | Public | `NotFoundPage` | 404 fallback |

---

## 4. Architecture & Security Decisions

- **JWT session handling (`AuthContext.jsx`):** Stored in `sessionStorage` (`twiggy_genie_jwt`) and cleared on logout or HTTP `401` expiry. Protected routes redirect to `/login`.
- **Single-restaurant cart conflict modal (`CartContext.jsx` + `ReplaceCartModal.jsx`):** Never silently replaces a cart from another restaurant; requires explicit click.
- **Authenticated Fetch-based SSE (`api/sse.js`):** Handles `POST /api/v1/agent/chat/stream` and `GET /api/v1/orders/{id}/stream` with Bearer auth, partial chunk buffering, CRLF/LF normalization, multi-line `data:` fields, malformed JSON safety, and `AbortController` cleanup.
- **Explicit two-stage human consent (`CheckoutPage.jsx` + `OrderConfirmationModal.jsx`):**
  - Never places an order on preview.
  - Uses a ref submission lock to prevent duplicate clicks.
  - For orders `> ₹2,000`: Step 1 click only transitions to the separate Step 2 High-Value Approval modal displaying the exact total; Step 2 click invokes `POST /api/v1/orders/confirmations/{id}/approve-high-value` followed by `POST /api/v1/orders` with both tokens.
  - Never auto-retries uncertain order placement network errors.
- **Untrusted content rendering:** No `dangerouslySetInnerHTML` anywhere. Restaurant descriptions render as escaped plain text with an explicit untrusted-data notice.
- **Live order tracking (G3):** Subscribes to `GET /api/v1/orders/{id}/stream` with zero Gemini API calls; closes cleanly on terminal status (`DELIVERED`/`CANCELLED`) or component unmount.
