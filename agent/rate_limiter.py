"""Concurrency-safe Gemini free-tier rate limiter and bounded retry helper.

Free-tier guardrails (configurable via env vars):
- Target RPM: 12 requests per rolling 60s window (safety margin below 15 RPM limit).
- Target TPM: 200,000 input tokens per rolling 60s window (below 250,000 TPM limit).
- Target RPD: 480 requests per Pacific Time day (America/Los_Angeles, PST/PDT with DST; margin below 500 RPD limit).
- Counts EVERY actual Gemini API attempt (including retries) across all users & conversations.
- Uses bounded exponential backoff with jitter on HTTP 429 / 503 only, honoring provider
  Retry-After / retryDelay hints when available, strictly bounded by caller timeout.
- NEVER retries non-retryable errors (400/401/403/404) or uncertain commerce/order mutations.

Single-process limitation:
    Counters are stored in memory inside the running Python process (`--workers 1` on Render).
    Process restarts reset counters, and multi-worker/horizontal deployments should swap this
    module for a Redis-backed limiter to enforce a cluster-wide ceiling.
"""

from __future__ import annotations

import asyncio
import random
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _pacific_day_string(now_utc: datetime | None = None) -> str:
    """Return YYYY-MM-DD in America/Los_Angeles (PST/PDT with DST).

    Google AI Studio / Gemini Developer API free-tier RPD resets at midnight Pacific Time.
    Uses ZoneInfo when system tzdata is present, with exact US DST fallback (2nd Sun Mar
    02:00 PST -> 1st Sun Nov 02:00 PDT) for minimal containers lacking tzdata.
    """
    utc = now_utc or datetime.now(timezone.utc)
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=timezone.utc)
    try:
        return utc.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except ZoneInfoNotFoundError:
        year = utc.year
        # 2nd Sunday in March (10:00 UTC = 02:00 PST)
        mar1 = datetime(year, 3, 1, tzinfo=timezone.utc)
        dst_start = mar1 + timedelta(days=((6 - mar1.weekday()) % 7) + 7, hours=10)
        # 1st Sunday in November (09:00 UTC = 02:00 PDT)
        nov1 = datetime(year, 11, 1, tzinfo=timezone.utc)
        dst_end = nov1 + timedelta(days=((6 - nov1.weekday()) % 7), hours=9)
        offset = timedelta(hours=-7) if dst_start <= utc < dst_end else timedelta(hours=-8)
        return (utc + offset).strftime("%Y-%m-%d")


class GeminiQuotaError(RuntimeError):
    """Raised when local free-tier quota guard blocks a request before hitting Google AI."""

    def __init__(self, code: str, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_after_seconds = retry_after_seconds


class GeminiRateLimiter:
    """Process-wide, thread-safe rolling-window RPM/TPM + Pacific Time day RPD limiter."""

    def __init__(
        self,
        *,
        max_rpm: int = 12,
        max_tpm: int = 200_000,
        max_rpd: int = 480,
        window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
        utc_day_fn: Callable[[], str] | None = None,
    ) -> None:
        self.max_rpm = max(1, int(max_rpm))
        self.max_tpm = max(1000, int(max_tpm))
        self.max_rpd = max(1, int(max_rpd))
        self.window_seconds = float(window_seconds)
        self._clock = clock or time.monotonic
        self._utc_day_fn = utc_day_fn or _pacific_day_string

        self._lock = threading.Lock()
        self._request_times: deque[float] = deque()
        self._token_events: deque[tuple[float, int]] = deque()
        self._current_day: str = self._utc_day_fn()
        self._daily_requests: int = 0
        self._total_attempts: int = 0

    def _prune_locked(self, now: float) -> None:
        today = self._utc_day_fn()
        if today != self._current_day:
            self._current_day = today
            self._daily_requests = 0

        cutoff = now - self.window_seconds
        while self._request_times and self._request_times[0] <= cutoff:
            self._request_times.popleft()
        while self._token_events and self._token_events[0][0] <= cutoff:
            self._token_events.popleft()

    def try_acquire(self, *, estimated_input_tokens: int = 1500) -> tuple[bool, float, str | None]:
        """Attempt to reserve one Gemini API attempt slot.

        Returns (allowed, retry_after_seconds, error_code).
        """
        est = max(0, int(estimated_input_tokens))
        with self._lock:
            now = self._clock()
            self._prune_locked(now)

            if self._daily_requests >= self.max_rpd:
                return False, 60.0, "LLM_DAILY_QUOTA_REACHED"

            if len(self._request_times) >= self.max_rpm:
                wait = max(0.05, self.window_seconds - (now - self._request_times[0]) + 0.05)
                return False, wait, "LLM_RATE_LIMITED"

            window_tokens = sum(t for _ts, t in self._token_events)
            if window_tokens + est > self.max_tpm and self._token_events:
                wait = max(0.05, self.window_seconds - (now - self._token_events[0][0]) + 0.05)
                return False, wait, "LLM_TPM_LIMITED"

            self._request_times.append(now)
            if est > 0:
                self._token_events.append((now, est))
            self._daily_requests += 1
            self._total_attempts += 1
            return True, 0.0, None

    def record_actual_tokens(self, *, estimated_input_tokens: int, actual_prompt_tokens: int) -> None:
        """Adjust the latest rolling-window token accounting with real API prompt tokens."""
        delta = int(actual_prompt_tokens) - max(0, int(estimated_input_tokens))
        if delta == 0:
            return
        with self._lock:
            now = self._clock()
            self._prune_locked(now)
            if delta > 0:
                self._token_events.append((now, delta))
            elif self._token_events:
                # Reclaim excess estimate without going negative
                ts, val = self._token_events[-1]
                new_val = max(0, val + delta)
                self._token_events[-1] = (ts, new_val)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            self._prune_locked(now)
            return {
                "max_rpm": self.max_rpm,
                "max_tpm": self.max_tpm,
                "max_rpd": self.max_rpd,
                "requests_last_minute": len(self._request_times),
                "tokens_last_minute": sum(t for _ts, t in self._token_events),
                "daily_requests": self._daily_requests,
                "daily_remaining": max(0, self.max_rpd - self._daily_requests),
                "total_attempts": self._total_attempts,
                "quota_day_pt": self._current_day,
                "quota_reset_timezone": "America/Los_Angeles",
            }

    def reset(self) -> None:
        with self._lock:
            self._request_times.clear()
            self._token_events.clear()
            self._daily_requests = 0
            self._total_attempts = 0
            self._current_day = self._utc_day_fn()


_SHARED_LIMITER_LOCK = threading.Lock()
_SHARED_LIMITER: GeminiRateLimiter | None = None


def get_gemini_rate_limiter(*, max_rpm: int = 12, max_tpm: int = 200_000, max_rpd: int = 480) -> GeminiRateLimiter:
    """Return the singleton process-wide Gemini rate limiter."""
    global _SHARED_LIMITER
    with _SHARED_LIMITER_LOCK:
        if _SHARED_LIMITER is None:
            _SHARED_LIMITER = GeminiRateLimiter(
                max_rpm=max_rpm, max_tpm=max_tpm, max_rpd=max_rpd
            )
        return _SHARED_LIMITER


def extract_retry_after_seconds(exc: Exception) -> float | None:
    """Best-effort extraction of Retry-After or Gemini retryDelay from exception metadata/text."""
    # Check structured HTTP response headers if present
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if headers and isinstance(headers, dict):
        ra = headers.get("retry-after") or headers.get("Retry-After")
        if ra:
            try:
                return max(0.0, float(ra))
            except ValueError:
                pass
    text = str(exc)
    m = re.search(r"retry\s*(?:in|after|delay)[\"']?\s*[:=]?\s*[\"']?(\d+(?:\.\d+)?)\s*s?", text, re.I)
    if m:
        try:
            return max(0.0, float(m.group(1)))
        except ValueError:
            pass
    return None


def is_retryable_gemini_error(exc: Exception) -> bool:
    """Return True strictly for transient HTTP 429 / 503 / capacity errors."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in {429, 503}:
        return True
    if code in {400, 401, 403, 404}:
        return False
    msg = str(exc).lower()
    if any(tok in msg for tok in ("429", "resource_exhausted", "503", "unavailable", "overloaded", "rate limit")):
        return True
    return False


def estimate_prompt_tokens(system_instruction: str, contents: Any) -> int:
    """Conservative ~4 chars/token estimate used only for pre-flight TPM admission control."""
    chars = len(system_instruction or "")
    for c in contents or []:
        parts = getattr(c, "parts", None) or []
        for p in parts:
            txt = getattr(p, "text", None)
            if txt:
                chars += len(txt)
            elif getattr(p, "function_response", None) is not None:
                chars += len(str(p.function_response))
            elif getattr(p, "function_call", None) is not None:
                chars += len(str(p.function_call))
    return max(256, int(chars / 3.8))


async def call_gemini_with_rate_limit_and_retry(
    fn: Callable[[], Any],
    *,
    limiter: GeminiRateLimiter,
    timeout_seconds: float,
    max_retries: int = 2,
    base_backoff_seconds: float = 1.5,
    max_backoff_seconds: float = 8.0,
    estimated_input_tokens: int = 1500,
    sleep_fn: Callable[[float], Any] | None = None,
    jitter_fn: Callable[[], float] | None = None,
) -> Any:
    """Invoke a stateless Gemini `generate_content` call under shared quota guard + bounded retry.

    Never wraps cart mutations or order placement — only the read/reasoning LLM call itself.
    """
    sleeper = sleep_fn or asyncio.sleep
    jitter = jitter_fn or (lambda: random.uniform(0.0, 0.35))
    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        # 1) Reserve a shared RPM/TPM/RPD slot (waiting briefly if within deadline)
        while True:
            allowed, wait_s, code = limiter.try_acquire(
                estimated_input_tokens=estimated_input_tokens
            )
            if allowed:
                break
            if code == "LLM_DAILY_QUOTA_REACHED":
                raise GeminiQuotaError(
                    code,
                    "Daily AI assistant free-tier quota has been reached. "
                    "You can still browse restaurants, manage your cart, and place orders directly.",
                    retry_after_seconds=wait_s,
                )
            remaining = deadline - time.monotonic()
            if wait_s > max(0.0, remaining - 1.0):
                raise GeminiQuotaError(
                    "LLM_RATE_LIMITED",
                    "The AI assistant is busy right now (free-tier rate limit). "
                    "Please try again in a few seconds, or use the menu & cart directly.",
                    retry_after_seconds=wait_s,
                )
            await sleeper(min(wait_s, max(0.05, remaining - 1.0)))

        # 2) Execute the single stateless LLM call within remaining timeout
        remaining = max(1.0, deadline - time.monotonic())
        try:
            response = await asyncio.wait_for(asyncio.to_thread(fn), timeout=remaining)
            meta = getattr(response, "usage_metadata", None)
            actual_prompt = int(getattr(meta, "prompt_token_count", 0) or 0) if meta else 0
            if actual_prompt > 0:
                limiter.record_actual_tokens(
                    estimated_input_tokens=estimated_input_tokens,
                    actual_prompt_tokens=actual_prompt,
                )
            return response
        except Exception as exc:
            last_exc = exc
            if attempt >= max_retries or not is_retryable_gemini_error(exc):
                raise
            hint = extract_retry_after_seconds(exc)
            exp = min(max_backoff_seconds, base_backoff_seconds * (2 ** attempt))
            delay = min(max_backoff_seconds, (hint if hint is not None else exp) + jitter())
            remaining_after = deadline - time.monotonic()
            if delay >= max(0.5, remaining_after - 1.0):
                raise
            await sleeper(delay)

    assert last_exc is not None
    raise last_exc
