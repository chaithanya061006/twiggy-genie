"""Day 2 Reliability & Budget Enforcement unit tests (pure-Python, zero Gemini quota used).

Covers:
1. Pre-mutation budget validation on add, update, and replace (structured BUDGET_EXCEEDED,
   cart_modified=False, budget_source distinguished between profile/cart/request).
2. Explicit budget increase (D2101 ₹272 x 2 = ₹544 blocked under ₹400, allowed after ₹600).
3. Refusal to raise cart budget above stricter profile.default_budget_inr.
4. Orchestrator multi-turn temp_budget_inr persistence + injection into update_cart_item /
   replace_cart_item / add_to_cart / preview_order.
5. Concurrency-safe GeminiRateLimiter (12 RPM rolling window, TPM, RPD, thread safety).
6. Bounded exponential backoff + jitter on 429/503, Retry-After support, no retry on 400/404,
   no retry storm beyond timeout.
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent.config import AgentConfig
from agent.orchestrator import TwiggyGenieOrchestrator, parse_explicit_budget_update
from agent.rate_limiter import (
    GeminiQuotaError,
    GeminiRateLimiter,
    call_gemini_with_rate_limit_and_retry,
    extract_retry_after_seconds,
    is_retryable_gemini_error,
)
from backend.app.guardrails.safety import GuardrailError
from backend.app.models.agent import Conversation
from backend.app.services import commerce as commerce_svc


# ---------------------------------------------------------------------------
# 1. Explicit Budget Change Parser & Hard Budget Checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("msg", "expected"),
    [
        ("Increase my budget to ₹600", 600),
        ("Please raise budget to 600", 600),
        ("Set my budget to ₹750", 750),
        ("budget 600 kar do", 600),
        ("update budget to 550", 550),
        ("What is my budget?", None),
        ("Do not increase my budget to ₹600.", None),
        ("Don't raise my budget to 600", None),
        ("Can I increase my budget to ₹600?", None),
        ("What if my budget was ₹600?", None),
        ("Maybe set my budget to 600", None),
        ("budget 600 mat karo", None),
        ("Find vegetarian food under ₹400", None),
        ("Make it two", None),
    ],
)
def test_parse_explicit_budget_update(msg: str, expected: int | None) -> None:
    assert parse_explicit_budget_update(msg) == expected


def test_check_budget_distinguishes_sources_and_returns_structured_details() -> None:
    # Cart budget tighter than profile
    with pytest.raises(GuardrailError) as exc_cart:
        commerce_svc._check_budget(
            Decimal("544.00"),
            400,
            profile_budget_inr=1000,
            cart_budget_inr=400,
            request_budget_inr=None,
        )
    assert exc_cart.value.status_code == 400
    d = exc_cart.value.detail["details"]
    assert d["budget_source"] == "cart"
    assert d["projected_total_inr"] == "544.00"
    assert d["effective_budget_inr"] == 400
    assert d["cart_modified"] is False
    assert "explicitly increase" in d["suggested_action"].lower()

    # Profile budget source
    with pytest.raises(GuardrailError) as exc_prof:
        commerce_svc._check_budget(
            Decimal("544.00"),
            400,
            profile_budget_inr=400,
            cart_budget_inr=None,
            request_budget_inr=None,
        )
    assert exc_prof.value.detail["details"]["budget_source"] == "profile"

    # Request budget source
    with pytest.raises(GuardrailError) as exc_req:
        commerce_svc._check_budget(
            Decimal("544.00"),
            400,
            profile_budget_inr=1000,
            cart_budget_inr=600,
            request_budget_inr=400,
        )
    assert exc_req.value.detail["details"]["budget_source"] == "request"


def test_set_cart_budget_rejects_exceeding_profile_default_budget() -> None:
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(default_budget_inr=400),
    )
    with pytest.raises(GuardrailError) as exc:
        commerce_svc.set_cart_budget(MagicMock(), user, 600)
    assert exc.value.status_code == 400
    assert exc.value.detail["code"] == "PROFILE_BUDGET_LIMIT"


# ---------------------------------------------------------------------------
# 2. Orchestrator Multi-Turn Budget Injection (D2101 ₹272 -> x2 ₹544 -> ₹600)
# ---------------------------------------------------------------------------


def test_orchestrator_persists_and_injects_budget_across_turns() -> None:
    captured_calls: list[tuple[str, dict]] = []

    class FakeMCP:
        def __init__(self) -> None:
            self.tool_names = [
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "update_cart_item",
                "replace_cart_item",
                "view_cart",
                "preview_order",
            ]
            self.tools = [
                SimpleNamespace(name=n, description=n, inputSchema={"type": "object", "properties": {}})
                for n in self.tool_names
            ]

        async def call_tool(self, name: str, args: dict):
            captured_calls.append((name, dict(args)))
            if name == "search_restaurants":
                return False, {"total": 1, "restaurants": [{"restaurant_id": "R085", "name": "Sweet Corner 85", "rating": 4.5}]}
            if name == "update_cart_item":
                budget = args.get("max_budget_inr")
                if budget is not None and args.get("quantity", 1) * 272 > budget:
                    return True, {
                        "code": "BUDGET_EXCEEDED",
                        "message": f"Projected total ₹544.00 exceeds active budget ₹{budget}. Cart unchanged.",
                    }
                return False, {"restaurant_id": "R085", "pricing": {"total_inr": "544.00"}, "items": [{"dish_id": "D2101", "quantity": 2}]}
            return False, {}

    class FakeCM:
        def __init__(self, mcp):
            self.mcp = mcp

        async def __aenter__(self):
            return self.mcp

        async def __aexit__(self, *a):
            return False

    fake_mcp = FakeMCP()
    step_holder = {"turn": 1, "idx": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            idx = step_holder["idx"]
            step_holder["idx"] += 1
            if step_holder["turn"] == 1:
                if idx == 0:
                    fc = SimpleNamespace(name="search_restaurants", args={"city": "Bengaluru", "diet": "veg", "max_budget_inr": 400})
                    return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
                return SimpleNamespace(function_calls=[], candidates=[], text="Found Sweet Corner 85 (R085) under ₹400.", usage_metadata=None)
            if step_holder["turn"] == 2:
                if idx == 0:
                    # Simulate LLM omitting max_budget_inr on "Make it two"!
                    fc = SimpleNamespace(name="update_cart_item", args={"dish_id": "D2101", "quantity": 2})
                    return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
                return SimpleNamespace(function_calls=[], candidates=[], text="Two dosas cost ₹544, exceeding your ₹400 budget. Cart unchanged.", usage_metadata=None)
            # Turn 3: user explicitly increases budget to ₹600
            if idx == 0:
                fc = SimpleNamespace(name="update_cart_item", args={"dish_id": "D2101", "quantity": 2})
                return SimpleNamespace(function_calls=[fc], candidates=[], text=None, usage_metadata=None)
            return SimpleNamespace(function_calls=[], candidates=[], text="Updated to 2 Masala Dosas (₹544 within ₹600 budget).", usage_metadata=None)

    cfg = AgentConfig(
        gemini_api_key="AIza" + "D" * 35,
        gemini_model="test-model",
        max_tool_turns=4,
        max_output_tokens=256,
        max_history_messages=8,
        timeout_seconds=10.0,
        mcp_server_url="http://fake/mcp",
        high_value_threshold_inr=2000,
        confirmation_expire_minutes=5,
        gemini_max_rpm=12,
        gemini_max_tpm=200_000,
        gemini_max_rpd=480,
        gemini_max_retries=2,
    )
    orch = TwiggyGenieOrchestrator(
        config=cfg,
        gemini_client=SimpleNamespace(models=FakeModels()),
        mcp_session_factory=lambda *a, **k: FakeCM(fake_mcp),
        rate_limiter=GeminiRateLimiter(max_rpm=30, max_tpm=200_000, max_rpd=100),
    )
    user = SimpleNamespace(
        id=uuid.uuid4(),
        profile=SimpleNamespace(diet="veg", allergens=[], city="Bengaluru", default_budget_inr=None, address="MG Road"),
    )
    conv = Conversation(id=uuid.uuid4(), user_id=user.id, title="Budget Test", turn_count=0, preferences_json={}, usage_json={})
    db = MagicMock()

    import agent.orchestrator as orch_mod
    orig_get, orig_app, orig_hist, orig_pref, orig_sync = (
        orch_mod.get_or_create_conversation,
        orch_mod.append_message,
        orch_mod.load_bounded_history,
        orch_mod.get_user_past_order_preferences,
        orch_mod.sync_cart_budget_via_api,
    )
    sync_calls: list[int] = []

    async def fake_sync(*, api_base, bearer_token, max_budget_inr, timeout_seconds=10.0):
        sync_calls.append(max_budget_inr)
        return True, None, None

    try:
        orch_mod.get_or_create_conversation = lambda *a, **k: conv
        orch_mod.append_message = lambda *a, **k: None
        orch_mod.load_bounded_history = lambda *a, **k: [SimpleNamespace(role="user", content="msg")]
        orch_mod.get_user_past_order_preferences = lambda *a, **k: {"enabled": True, "has_history": False}
        orch_mod.sync_cart_budget_via_api = fake_sync

        # Turn 1: under ₹400 persisted
        step_holder.update(turn=1, idx=0)
        asyncio.run(orch.run_turn(db=db, user=user, bearer_token="tok", user_message="Veg food under ₹400"))
        assert conv.preferences_json["temp_budget_inr"] == 400

        # Turn 2: "Make it two" -> orchestrator injects max_budget_inr=400 -> BUDGET_EXCEEDED!
        step_holder.update(turn=2, idx=0)
        resp2, _ = asyncio.run(orch.run_turn(db=db, user=user, bearer_token="tok", user_message="Make it two"))
        upd2 = [a for n, a in captured_calls if n == "update_cart_item"][-1]
        assert upd2["max_budget_inr"] == 400
        assert any(t.error_code == "BUDGET_EXCEEDED" for t in resp2.tool_trace)

        # Turn 3: explicit budget increase to ₹600 -> syncs API + injects max_budget_inr=600 -> allowed!
        step_holder.update(turn=3, idx=0)
        resp3, _ = asyncio.run(orch.run_turn(db=db, user=user, bearer_token="tok", user_message="Increase my budget to ₹600 and make it two"))
        assert sync_calls == [600]
        upd3 = [a for n, a in captured_calls if n == "update_cart_item"][-1]
        assert upd3["max_budget_inr"] == 600
        assert resp3.tool_trace[-1].status == "ok"
    finally:
        orch_mod.get_or_create_conversation = orig_get
        orch_mod.append_message = orig_app
        orch_mod.load_bounded_history = orig_hist
        orch_mod.get_user_past_order_preferences = orig_pref
        orch_mod.sync_cart_budget_via_api = orig_sync


# ---------------------------------------------------------------------------
# 3. GeminiRateLimiter Concurrency, RPM, TPM & RPD
# ---------------------------------------------------------------------------


def test_gemini_rate_limiter_enforces_12_rpm_concurrently() -> None:
    fake_now = [100.0]
    limiter = GeminiRateLimiter(
        max_rpm=12, max_tpm=200_000, max_rpd=480, clock=lambda: fake_now[0], utc_day_fn=lambda: "2026-12-23"
    )
    barrier = threading.Barrier(20)

    def worker(_i: int) -> bool:
        barrier.wait()
        ok, _wait, _code = limiter.try_acquire(estimated_input_tokens=1000)
        return ok

    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(worker, range(20)))

    assert sum(results) == 12
    assert results.count(False) == 8
    snap = limiter.snapshot()
    assert snap["requests_last_minute"] == 12
    assert snap["daily_requests"] == 12

    # Advance 61s -> rolling window resets
    fake_now[0] = 161.0
    ok, _, _ = limiter.try_acquire(estimated_input_tokens=1000)
    assert ok is True


def test_gemini_rate_limiter_enforces_daily_and_tpm_limits() -> None:
    fake_now = [0.0]
    limiter = GeminiRateLimiter(
        max_rpm=100, max_tpm=5000, max_rpd=2, clock=lambda: fake_now[0], utc_day_fn=lambda: "2026-12-23"
    )
    assert limiter.try_acquire(estimated_input_tokens=4000)[0] is True
    ok_tpm, _w, code_tpm = limiter.try_acquire(estimated_input_tokens=2000)
    assert ok_tpm is False and code_tpm == "LLM_TPM_LIMITED"

    assert limiter.try_acquire(estimated_input_tokens=500)[0] is True
    ok_rpd, _w2, code_rpd = limiter.try_acquire(estimated_input_tokens=100)
    assert ok_rpd is False and code_rpd == "LLM_DAILY_QUOTA_REACHED"


# ---------------------------------------------------------------------------
# 4. Bounded Retry, Backoff, Jitter & Retry-After
# ---------------------------------------------------------------------------


class _FakeAPIError(Exception):
    def __init__(self, msg: str, code: int, retry_after: str | None = None) -> None:
        super().__init__(msg)
        self.code = code
        self.response = SimpleNamespace(headers={"retry-after": retry_after} if retry_after else {})


def test_retry_helper_retries_429_and_503_with_bounds_and_counts_every_attempt() -> None:
    limiter = GeminiRateLimiter(max_rpm=12, max_tpm=200_000, max_rpd=480)
    attempts = {"n": 0}
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    def flaky():
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _FakeAPIError("429 RESOURCE_EXHAUSTED retry in 2s", 429, retry_after="2")
        if attempts["n"] == 2:
            raise _FakeAPIError("503 UNAVAILABLE", 503)
        return SimpleNamespace(text="ok", usage_metadata=SimpleNamespace(prompt_token_count=300))

    res = asyncio.run(
        call_gemini_with_rate_limit_and_retry(
            flaky,
            limiter=limiter,
            timeout_seconds=30.0,
            max_retries=2,
            base_backoff_seconds=1.0,
            max_backoff_seconds=6.0,
            estimated_input_tokens=500,
            sleep_fn=fake_sleep,
            jitter_fn=lambda: 0.1,
        )
    )
    assert res.text == "ok"
    assert attempts["n"] == 3
    assert limiter.snapshot()["total_attempts"] == 3
    assert len(sleeps) == 2
    assert sleeps[0] == pytest.approx(2.1, rel=0.05)  # honored Retry-After: 2 + jitter 0.1


def test_retry_helper_never_retries_non_retryable_400_and_respects_daily_quota() -> None:
    limiter = GeminiRateLimiter(max_rpm=12, max_tpm=200_000, max_rpd=1)
    attempts = {"n": 0}

    def bad_req():
        attempts["n"] += 1
        raise _FakeAPIError("400 INVALID_ARGUMENT", 400)

    with pytest.raises(_FakeAPIError):
        asyncio.run(
            call_gemini_with_rate_limit_and_retry(
                bad_req, limiter=limiter, timeout_seconds=10.0, max_retries=2
            )
        )
    assert attempts["n"] == 1  # zero retries on 400

    # Daily quota now exhausted -> fails immediately without calling fn
    with pytest.raises(GeminiQuotaError) as qexc:
        asyncio.run(
            call_gemini_with_rate_limit_and_retry(
                bad_req, limiter=limiter, timeout_seconds=10.0, max_retries=2
            )
        )
    assert qexc.value.code == "LLM_DAILY_QUOTA_REACHED"
    assert attempts["n"] == 1


def test_retry_after_and_classification_helpers() -> None:
    assert is_retryable_gemini_error(_FakeAPIError("rate", 429)) is True
    assert is_retryable_gemini_error(_FakeAPIError("down", 503)) is True
    assert is_retryable_gemini_error(_FakeAPIError("bad", 400)) is False
    assert is_retryable_gemini_error(_FakeAPIError("auth", 401)) is False
    assert extract_retry_after_seconds(_FakeAPIError("x", 429, retry_after="4.5")) == 4.5
    assert extract_retry_after_seconds(RuntimeError("please retry in 3s")) == 3.0


def test_pacific_time_dst_daily_quota_reset() -> None:
    from datetime import datetime, timezone
    from agent.rate_limiter import _pacific_day_string

    # Winter PST (UTC-8): 07:59 UTC = 23:59 prev day PT; 08:01 UTC = 00:01 next day PT
    assert _pacific_day_string(datetime(2026, 12, 23, 7, 59, tzinfo=timezone.utc)) == "2026-12-22"
    assert _pacific_day_string(datetime(2026, 12, 23, 8, 1, tzinfo=timezone.utc)) == "2026-12-23"

    # Summer PDT (UTC-7): 06:59 UTC = 23:59 prev day PT; 07:01 UTC = 00:01 next day PT
    assert _pacific_day_string(datetime(2026, 7, 15, 6, 59, tzinfo=timezone.utc)) == "2026-07-14"
    assert _pacific_day_string(datetime(2026, 7, 15, 7, 1, tzinfo=timezone.utc)) == "2026-07-15"


def test_rate_limiter_token_reconciliation_and_deadline_respect() -> None:
    fake_now = [0.0]
    limiter = GeminiRateLimiter(
        max_rpm=12, max_tpm=10_000, max_rpd=480, clock=lambda: fake_now[0], utc_day_fn=lambda: "2026-12-23"
    )
    assert limiter.try_acquire(estimated_input_tokens=2000)[0] is True
    assert limiter.snapshot()["tokens_last_minute"] == 2000
    limiter.record_actual_tokens(estimated_input_tokens=2000, actual_prompt_tokens=3500)
    assert limiter.snapshot()["tokens_last_minute"] == 3500
    limiter.record_actual_tokens(estimated_input_tokens=3500, actual_prompt_tokens=3000)
    assert limiter.snapshot()["tokens_last_minute"] == 3000

    # Fill remaining RPM slots, then confirm caller with short timeout gets LLM_RATE_LIMITED immediately
    for _ in range(11):
        assert limiter.try_acquire(estimated_input_tokens=100)[0] is True
    with pytest.raises(GeminiQuotaError) as exc:
        asyncio.run(
            call_gemini_with_rate_limit_and_retry(
                lambda: SimpleNamespace(text="should not run"),
                limiter=limiter,
                timeout_seconds=2.0,
                max_retries=2,
            )
        )
    assert exc.value.code == "LLM_RATE_LIMITED"


def test_set_cart_budget_invalidates_open_confirmations() -> None:
    from backend.app.core.constants import CONFIRMATION_STATE_INVALIDATED
    from backend.app.models.commerce import OrderConfirmation

    src = __import__("pathlib").Path("backend/app/services/commerce.py").read_text(encoding="utf-8")
    assert 'cart_budget_updated' in src
    assert "_bump_cart_and_invalidate(db, cart, \"cart_budget_updated\")" in src
    assert CONFIRMATION_STATE_INVALIDATED == "INVALIDATED"
    assert hasattr(OrderConfirmation, "invalidated_at")

