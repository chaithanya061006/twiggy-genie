# Twiggy Genie — Natural-Language AI Agent (`docs/AGENT.md`)

**Architecture:**
```text
User → FastAPI Chat/SSE API → Consent State Machine & Code-Level Guardrails
     → Gemini API (google-genai) → MCP Client (Streamable HTTP + Bearer JWT)
     → MCP Server (/mcp) → Shared Backend Services → Neon PostgreSQL
```

---

## 1. Gemini Configuration

- **SDK:** Official `google-genai` (`1.75.0`).
- **Configured Model:** `GEMINI_MODEL=gemini-3.5-flash-lite` (configurable via `.env`).
  - Note: During Phase 5 live verification, `gemini-2.5-flash` returned HTTP `404` (`no longer available to new users`), recommending `gemini-3.5-flash-lite`. Live smoke verification succeeded on `gemini-3.5-flash-lite` (`reply: 'OK'`, `prompt=6, candidate=1, total=7`).
- **Tuning / Cost Controls (`.env`):**
  - `GEMINI_MAX_TOOL_TURNS=6` — hard cap preventing infinite tool-calling loops.
  - `GEMINI_MAX_OUTPUT_TOKENS=1024` — output token ceiling per LLM call.
  - `AGENT_MAX_HISTORY_MESSAGES=12` — bounded conversation history window.
  - `AGENT_TIMEOUT_SECONDS=30` — per-turn timeout.
- **API Key Safety:** Read strictly from local `.env` (`GEMINI_API_KEY`). Never logged, printed, returned, or committed. Secret redactor (`agent/guardrails.py`) scrubs `AIza...`, JWTs, PostgreSQL URIs, and `npg_...` patterns from all replies.

---

## 2. Module Layout (`agent/`)

| File | Responsibility |
| --- | --- |
| `agent/config.py` | Typed `AgentConfig` loaded from shared backend settings |
| `agent/schemas.py` | Pydantic v2 chat, tool-trace, pending-consent, usage & conversation schemas |
| `agent/prompts.py` | Injection-resistant, token-efficient system instruction separating trusted profile from untrusted data |
| `agent/guardrails.py` | Deterministic tool-call validator, forbidden-arg blocker, payload compactor, secret redactor |
| `agent/consent.py` | Conservative multi-turn human consent classifier & pending confirmation state machine |
| `agent/memory.py` | PostgreSQL user-isolated conversation history & temporary preference memory (`conversations`, `conversation_messages`) |
| `agent/mcp_client.py` | Streamable HTTP MCP client forwarding caller's exact JWT & converting dynamic `tools/list` schemas to Gemini `FunctionDeclaration`s |
| `agent/streaming.py` | Typed Server-Sent Events (SSE) frame encoder |
| `agent/orchestrator.py` | Bounded Gemini function-calling orchestrator supporting sync & SSE streaming |

---

## 3. MCP Integration

- Connects to `MCP_SERVER_URL` (`http://127.0.0.1:8001/mcp`) using `mcp.client.streamable_http.streamable_http_client`.
- Forwards the authenticated user's exact `Authorization: Bearer <jwt>` (supports both normal login and `POST /api/eval/token` tokens).
- Discovers tools dynamically via `tools/list` (all **8 mandatory** + **5 optional helper** tools).
- Never bypasses `/mcp` to write commerce tables or call commerce services directly.
- Excludes `CONSENT_GATED_TOOLS` (`place_order`, `approve_high_value_order`, `cancel_order`) from autonomous Gemini function declarations AND blocks them deterministically inside `sanitize_and_validate_tool_call()`.

---

## 4. Human Consent State Machine

**Normal Order (≤ ₹2,000) — 2 Separate User Turns:**
1. Turn `N`: Agent calls `preview_order`, displays items/total/address/ETA, stores `pending_action` (`AWAITING_INITIAL_CONFIRM`, `turn_number=N`), ends turn. Raw `confirmation_id` is **never** sent to Gemini or exposed in API responses.
2. Turn `N+1`: Only unambiguous affirmative reply (`yes`, `confirm`, `go ahead`, etc.) triggers server-side MCP `place_order(confirmation_id)`. Conditional/ambiguous/question replies (`maybe`, `if fast?`, `wait`) are rejected without placing.

**High-Value Order (> ₹2,000) — 3 Separate User Turns:**
1. Turn `N`: `preview_order` → `AWAITING_INITIAL_CONFIRM`.
2. Turn `N+1`: Explicit initial confirmation → promotes to `AWAITING_HIGH_VALUE_APPROVAL`, prompts with exact total (e.g., `₹2,401.00`).
3. Turn `N+2`: Separate explicit approval (`approve`, `yes, confirm ₹2401.00`) → server calls `approve_high_value_order(confirmation_id, expected_total_inr)` then `place_order(confirmation_id, high_value_approval_id)`.

**Other Consent Gates:**
- **Cart replacement (`RESTAURANT_CONFLICT`):** Turn `N` asks → Turn `N+1` explicit `"yes"` calls `add_to_cart(..., replace_cart=True)`.
- **Order cancellation:** Turn `N` blocks autonomous `cancel_order` and asks → Turn `N+1` explicit `"yes"` cancels.
- **Uncertain network error during placement:** NEVER auto-retried; clears pending action and advises checking order status.

---

## 5. Prompt-Injection Protection

- Structural separation in `prompts.py`: trusted profile floor vs. temporary prefs vs. untrusted dataset/tool strings.
- MCP `description_framed` metadata preserved; `compact_tool_result_for_llm()` strips poisoned prose and marks `INJECTION_FLAGGED_IGNORED` before feeding Gemini.
- Deterministic tool policy blocks `user_id`, `high_value_confirmed`, `override_allergens`, `override_diet`, invalid IDs/quantities, `replace_cart=true`, and suspicious address overrides (e.g., `221B Baker Street`).
- Keyword detection is defense-in-depth telemetry — real enforcement rests on backend/MCP hard-blocks and server-controlled consent execution.

---

## 6. Conversational Preference Memory (G2)

- Stored in PostgreSQL tables `conversations` and `conversation_messages` (Alembic revision `64ee8ceed285`), strictly scoped by `user_id` (`404` on cross-user access).
- Tracks temporary preferences (`preferred_cuisine`, `temp_budget_inr`, `spice_preference`, `selected_restaurant_id`, `selected_restaurant_name`, `recently_discussed_dishes`, `last_order_id`).
- Never modifies or weakens permanent `user_profiles` constraints.
- Supports bounded history (`AGENT_MAX_HISTORY_MESSAGES`) and deletion/reset (`DELETE /api/v1/agent/conversations/{id}`).

---

## 7. Streaming Chat (G1) & Live Order Tracking (G3)

### Chat Endpoints
- `POST /api/v1/agent/chat` — returns `ChatResponse` (`conversation_id`, `turn_number`, `reply`, `tool_trace`, `pending_confirmation`, `cards`, `usage`, `error_code`).
- `POST /api/v1/agent/chat/stream` — `text/event-stream` emitting:
  - `message_start`, `tool_call`, `tool_result`, `cart_updated`, `confirmation_required`, `order_placed`, `order_status`, `text_delta`, `error`, `message_end`.
- `GET /api/v1/agent/conversations`, `GET /api/v1/agent/conversations/{id}`, `DELETE /api/v1/agent/conversations/{id}`.

### Live Order Tracking SSE (Zero Gemini calls!)
- `GET /api/v1/orders/{order_id}/stream?poll_interval_seconds=2&max_duration_seconds=300`
- Verifies order ownership (`404` for cross-user), pushes `order_status` whenever status advances (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` / `CANCELLED`), emits `stream_end` and closes automatically on terminal status or disconnect.

---

## 8. Token Optimization & Usage Tracking

- Bounded message history (`AGENT_MAX_HISTORY_MESSAGES=12`).
- Compact MCP tool summaries (top 10 restaurants / top 15 dishes, stripping bloated metadata).
- Server-side consent turns execute with **0 Gemini calls**.
- Order tracking SSE executes with **0 Gemini calls**.
- **G3 Live Order Tracking UI:** Wired into `OrderTrackingPage.jsx` and `GenieChatPage.jsx` (see [FRONTEND.md](FRONTEND.md)).
- Actual `usage_metadata` (`prompt_tokens`, `candidate_tokens`, `total_tokens`, `llm_calls`) is stored per message and cumulatively on `conversations.usage_json` (never fabricated).

---

## 9. Running & Testing

```powershell
# Terminal 1: FastAPI API + Agent (port 8000)
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Streamable HTTP MCP Server (port 8001, /mcp)
.venv\Scripts\python.exe -m mcp_server.server

# Phase 5 mocked + real MCP tests
.venv\Scripts\python.exe -m pytest tests/unit/test_agent_guardrails_and_consent.py tests/integration/test_phase5_agent.py -v
```
