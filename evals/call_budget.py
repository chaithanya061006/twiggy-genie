"""Thread-safe evaluation call-budget enforcement for Gemini generation requests.

This module lives strictly inside ``evals/`` and provides pre-request and retry-aware
gating so evaluation runs cannot silently exceed an approved generation-call cap.

Important limitation for remote black-box API runs:
When the evaluation harness calls a deployed HTTP endpoint (e.g. ``/api/v1/agent/chat``),
a single HTTP request may trigger multiple internal server-side Gemini tool-loop calls
without exposing an intermediate callback to the client. This budget guard:
  1. Guarantees zero overrun for direct/local per-call and per-retry execution paths.
  2. For remote HTTP runs, checks remaining budget strictly before every HTTP request
     and retry, disables/aborts retries as soon as remaining budget is exhausted,
     reconciles exact server-reported ``usage.llm_calls`` immediately after every
     response, and halts cleanly before any subsequent request.
"""

from __future__ import annotations

import threading
from typing import Any, Awaitable, Callable, TypeVar

T = TypeVar("T")


class CallBudgetExceeded(RuntimeError):
    """Raised before issuing a request when the approved generation-call cap would be exceeded."""


class EvaluationCallBudget:
    """Tracks reserved, consumed, and blocked evaluation generation calls."""

    def __init__(self, max_calls: int, *, min_calls_per_remote_request: int = 1) -> None:
        if max_calls < 0:
            raise ValueError("max_calls must be >= 0")
        if min_calls_per_remote_request < 1:
            raise ValueError("min_calls_per_remote_request must be >= 1")
        self._lock = threading.Lock()
        self.max_calls = int(max_calls)
        self.min_calls_per_remote_request = int(min_calls_per_remote_request)
        self._used_calls = 0
        self._reserved_calls = 0
        self._blocked_attempts = 0

    @property
    def used_calls(self) -> int:
        with self._lock:
            return self._used_calls

    @property
    def reserved_calls(self) -> int:
        with self._lock:
            return self._reserved_calls

    @property
    def blocked_attempts(self) -> int:
        with self._lock:
            return self._blocked_attempts

    @property
    def remaining(self) -> int:
        with self._lock:
            return max(0, self.max_calls - self._used_calls - self._reserved_calls)

    @property
    def overrun_calls(self) -> int:
        with self._lock:
            return max(0, self._used_calls - self.max_calls)

    @property
    def exhausted(self) -> bool:
        with self._lock:
            return (self._used_calls + self._reserved_calls) >= self.max_calls

    @property
    def exceeded(self) -> bool:
        with self._lock:
            return self._used_calls > self.max_calls

    def can_afford(self, expected: int = 1) -> bool:
        if expected < 0:
            raise ValueError("expected must be >= 0")
        with self._lock:
            return (self._used_calls + self._reserved_calls + expected) <= self.max_calls

    def reserve(self, count: int = 1) -> int:
        """Reserve ``count`` calls atomically BEFORE sending a request or retry."""
        if count <= 0:
            raise ValueError("count must be >= 1")
        with self._lock:
            projected = self._used_calls + self._reserved_calls + count
            if projected > self.max_calls:
                self._blocked_attempts += 1
                raise CallBudgetExceeded(
                    f"Call budget cap ({self.max_calls}) would be exceeded: "
                    f"used={self._used_calls}, reserved={self._reserved_calls}, requested={count}."
                )
            self._reserved_calls += count
            return count

    def consume(self, count: int = 1) -> int:
        """Atomically reserve and record ``count`` direct calls before execution."""
        if count <= 0:
            raise ValueError("count must be >= 1")
        with self._lock:
            projected = self._used_calls + self._reserved_calls + count
            if projected > self.max_calls:
                self._blocked_attempts += 1
                raise CallBudgetExceeded(
                    f"Call budget cap ({self.max_calls}) would be exceeded: "
                    f"used={self._used_calls}, reserved={self._reserved_calls}, requested={count}."
                )
            self._used_calls += count
            return self._used_calls

    def release_and_record(self, reserved: int, actual: int) -> bool:
        """Release a prior reservation and record actual consumed calls.

        Returns ``True`` if cumulative ``used_calls`` exceeded ``max_calls``
        (possible when a remote black-box request executed multiple internal calls).
        """
        if reserved < 0:
            raise ValueError("reserved must be >= 0")
        if actual < 0:
            raise ValueError("actual must be >= 0")
        with self._lock:
            self._reserved_calls = max(0, self._reserved_calls - reserved)
            self._used_calls += actual
            return self._used_calls > self.max_calls

    def release_unspent(self, reserved: int) -> None:
        """Release a reservation when a request provably never left the client."""
        if reserved < 0:
            raise ValueError("reserved must be >= 0")
        with self._lock:
            self._reserved_calls = max(0, self._reserved_calls - reserved)

    def snapshot(self) -> dict[str, int | bool]:
        with self._lock:
            return {
                "max_calls": self.max_calls,
                "used_calls": self._used_calls,
                "reserved_calls": self._reserved_calls,
                "remaining_calls": max(0, self.max_calls - self._used_calls - self._reserved_calls),
                "blocked_attempts": self._blocked_attempts,
                "overrun_calls": max(0, self._used_calls - self.max_calls),
                "exhausted": (self._used_calls + self._reserved_calls) >= self.max_calls,
                "exceeded": self._used_calls > self.max_calls,
            }


async def execute_with_call_budget_async(
    budget: EvaluationCallBudget,
    fn: Callable[[int], Awaitable[T]],
    *,
    max_retries: int = 0,
    estimated_calls_per_attempt: int = 1,
    should_retry: Callable[[T], bool] | None = None,
    actual_calls_extractor: Callable[[T], int] | None = None,
    on_retry_wait: Callable[[int], Awaitable[None]] | None = None,
) -> tuple[T, int]:
    """Execute ``fn(attempt)`` with strict pre-attempt budget checks on every retry."""
    last_result: T | None = None
    attempts_run = 0
    for attempt in range(max_retries + 1):
        reserved = budget.reserve(estimated_calls_per_attempt)
        attempts_run += 1
        try:
            result = await fn(attempt)
        except Exception:
            # Conservative: assume reserved call may have hit the provider.
            budget.release_and_record(reserved, reserved)
            raise
        actual = int(actual_calls_extractor(result)) if actual_calls_extractor else reserved
        budget.release_and_record(reserved, max(0, actual))
        last_result = result
        if should_retry is None or not should_retry(result) or attempt >= max_retries:
            return result, attempts_run
        if not budget.can_afford(estimated_calls_per_attempt):
            return result, attempts_run
        if on_retry_wait is not None:
            await on_retry_wait(attempt)
    assert last_result is not None
    return last_result, attempts_run
