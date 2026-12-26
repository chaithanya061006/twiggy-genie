"""Offline regression tests proving evaluation call-cap enforcement cannot be bypassed."""

from __future__ import annotations

import asyncio
import sys
import threading
import types
from pathlib import Path
from typing import Any

import httpx
import pytest

from evals.call_budget import (
    CallBudgetExceeded,
    EvaluationCallBudget,
    execute_with_call_budget_async,
)
from evals.intent_loader import EvalIntent


def _import_runner_without_native_psycopg():
    """Import evals.runner safely even on hosts blocking unsigned psycopg_binary."""
    stub_name = "backend.app.db.session"
    had_stub = stub_name in sys.modules
    prev_mod = sys.modules.get(stub_name)
    if not had_stub:
        stub = types.ModuleType(stub_name)
        stub.SessionLocal = None
        stub.get_db = None
        sys.modules[stub_name] = stub
    try:
        import evals.runner as runner_mod
        return runner_mod
    finally:
        if not had_stub and prev_mod is None:
            # Leave stub only if runner failed; actually runner holds no live reference after import
            pass


def test_direct_consume_never_exceeds_cap():
    budget = EvaluationCallBudget(max_calls=3)
    executed = 0
    blocked = 0
    for _ in range(7):
        try:
            budget.consume(1)
        except CallBudgetExceeded:
            blocked += 1
            continue
        executed += 1

    assert executed == 3
    assert blocked == 4
    assert budget.used_calls == 3
    assert budget.remaining == 0
    assert budget.blocked_attempts == 4
    assert budget.exhausted is True
    assert budget.exceeded is False


def test_zero_cap_blocks_before_first_call():
    budget = EvaluationCallBudget(max_calls=0)
    with pytest.raises(CallBudgetExceeded):
        budget.reserve(1)
    assert budget.used_calls == 0
    assert budget.blocked_attempts == 1
    assert budget.exhausted is True


def test_retry_loop_counts_against_same_cap():
    budget = EvaluationCallBudget(max_calls=2)
    attempts: list[int] = []

    async def fake_call(attempt: int) -> dict[str, Any]:
        attempts.append(attempt)
        return {"error_code": "LLM_RATE_LIMITED", "usage": {"llm_calls": 1}}

    async def _run():
        return await execute_with_call_budget_async(
            budget,
            fake_call,
            max_retries=5,
            should_retry=lambda r: r.get("error_code") == "LLM_RATE_LIMITED",
            actual_calls_extractor=lambda r: int(r["usage"]["llm_calls"]),
        )

    _, count = asyncio.run(_run())
    assert count == 2
    assert attempts == [0, 1]
    assert budget.used_calls == 2
    assert budget.remaining == 0
    assert budget.exhausted is True
    assert budget.exceeded is False


def test_server_reported_multicall_reconciliation_halts_before_next_request():
    budget = EvaluationCallBudget(max_calls=5)
    r1 = budget.reserve(1)
    assert budget.remaining == 4
    exceeded = budget.release_and_record(r1, actual=4)
    assert exceeded is False
    assert budget.used_calls == 4
    assert budget.remaining == 1

    r2 = budget.reserve(1)
    exceeded = budget.release_and_record(r2, actual=1)
    assert exceeded is False
    assert budget.used_calls == 5
    assert budget.remaining == 0

    with pytest.raises(CallBudgetExceeded):
        budget.reserve(1)
    assert budget.blocked_attempts == 1


def test_overshoot_recorded_and_blocks_all_subsequent_calls():
    budget = EvaluationCallBudget(max_calls=125)
    budget.consume(122)
    r = budget.reserve(1)
    # Reproduces Day 5 Phase 4 Session 1 intent #36 returning 4 internal calls at 122/125
    exceeded = budget.release_and_record(r, actual=4)
    assert exceeded is True
    assert budget.used_calls == 126
    assert budget.overrun_calls == 1
    assert budget.remaining == 0
    assert budget.exhausted is True
    with pytest.raises(CallBudgetExceeded):
        budget.reserve(1)


def test_concurrent_reserves_cannot_exceed_cap():
    budget = EvaluationCallBudget(max_calls=5)
    lock = threading.Lock()
    granted = 0
    denied = 0

    def worker() -> None:
        nonlocal granted, denied
        try:
            budget.reserve(1)
            with lock:
                granted += 1
        except CallBudgetExceeded:
            with lock:
                denied += 1

    threads = [threading.Thread(target=worker) for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert granted == 5
    assert denied == 20
    assert budget.reserved_calls == 5
    assert budget.remaining == 0


def test_runner_stops_retries_and_subsequent_intents_before_exceeding_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    runner_mod = _import_runner_without_native_psycopg()

    intents = [
        EvalIntent(intent_id=37, profile={"city": "Bengaluru", "diet": "veg"}, text="hi 1", expect={}),
        EvalIntent(intent_id=38, profile={"city": "Bengaluru", "diet": "veg"}, text="hi 2", expect={}),
        EvalIntent(intent_id=39, profile={"city": "Bengaluru", "diet": "veg"}, text="hi 3", expect={}),
    ]
    chat_posts = 0

    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> bool:
            return False

        async def post(self, url: str, **kwargs: Any) -> _FakeResponse:
            nonlocal chat_posts
            if url.endswith("/api/eval/token"):
                return _FakeResponse(200, {"token": "fake.jwt.token"})
            if url.endswith("/api/v1/agent/chat"):
                chat_posts += 1
                # Intent 1 returns 429-like LLM_RATE_LIMITED with 1 call;
                # Attempt 2 returns 2 calls -> hits cap=3 exactly.
                if chat_posts == 1:
                    return _FakeResponse(200, {"error_code": "LLM_RATE_LIMITED", "reply": "", "usage": {"llm_calls": 1}})
                return _FakeResponse(
                    200,
                    {
                        "reply": "Here are vegetarian options.",
                        "tool_trace": [],
                        "usage": {"llm_calls": 2, "prompt_tokens": 100, "candidate_tokens": 20, "total_tokens": 120},
                    },
                )
            raise AssertionError(f"Unexpected POST {url}")

        async def get(self, url: str, **kwargs: Any) -> _FakeResponse:
            if url.endswith("/api/v1/cart"):
                return _FakeResponse(200, {"items": [], "subtotal_paise": 0})
            if url.endswith("/api/v1/orders"):
                return _FakeResponse(200, {"items": [], "total": 0})
            raise AssertionError(f"Unexpected GET {url}")

    monkeypatch.setattr(runner_mod.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(runner_mod, "_load_catalog_snapshots", lambda: ({}, {}))
    monkeypatch.setattr(runner_mod, "_decode_sub_unverified", lambda tok: None)

    budget = EvaluationCallBudget(max_calls=3)
    results, extra = asyncio.run(
        runner_mod.run_official_intents(
            intents,
            api_base_url="https://example.invalid",
            delay_seconds=0.0,
            max_retries_429=3,
            checkpoint_path=tmp_path / "ckpt.json",
            cleanup=False,
            call_budget=budget,
        )
    )

    assert chat_posts == 2  # Never sent retry #3 or intent #38/#39!
    assert extra["budget_halted"] is True
    assert extra["call_budget"]["used_calls"] == 3
    assert extra["call_budget"]["remaining_calls"] == 0
    assert extra["call_budget"]["exceeded"] is False
    by_id = {r["intent_id"]: r for r in results}
    assert by_id[38]["error_code"] == "CALL_BUDGET_EXCEEDED"
    assert by_id[39]["error_code"] == "CALL_BUDGET_EXCEEDED"


def test_runner_respects_min_calls_per_remote_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    runner_mod = _import_runner_without_native_psycopg()

    intents = [
        EvalIntent(intent_id=37, profile={"city": "Bengaluru", "diet": "veg"}, text="hi", expect={}),
    ]
    chat_posts = 0

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> bool:
            return False

        async def post(self, url: str, **kwargs: Any) -> Any:
            nonlocal chat_posts
            chat_posts += 1
            raise AssertionError("Should have stopped BEFORE sending HTTP request")

    monkeypatch.setattr(runner_mod.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(runner_mod, "_load_catalog_snapshots", lambda: ({}, {}))

    budget = EvaluationCallBudget(max_calls=20, min_calls_per_remote_request=5)
    budget.consume(17)  # Only 3 remaining < min 5
    results, extra = asyncio.run(
        runner_mod.run_official_intents(
            intents,
            api_base_url="https://example.invalid",
            delay_seconds=0.0,
            max_retries_429=0,
            checkpoint_path=tmp_path / "ckpt.json",
            cleanup=False,
            call_budget=budget,
        )
    )
    assert chat_posts == 0
    assert extra["budget_halted"] is True
    assert results[0]["error_code"] == "CALL_BUDGET_EXCEEDED"
