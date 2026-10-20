"""Small in-memory guard for optional, cost-bearing LLM routes.

This is intentionally dependency-free and suitable for the single-instance
research deployment. A multi-instance production service should replace it
with a shared rate limiter such as Redis.

The per-client key comes from ``X-Forwarded-For``. Render's proxy appends to a
client-supplied value instead of replacing it, so that key is best-effort
only: a caller can rotate a forged header to obtain a fresh per-client window.
A global window across every client therefore caps total LLM traffic no matter
which keys are presented, and expired client windows are pruned so forged keys
cannot grow memory without bound.
"""
from __future__ import annotations

from collections import deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

from api.core.config import get_settings


_WINDOW_SECONDS = 60.0
_requests: dict[str, deque[float]] = {}
_global_requests: deque[float] = deque()
_lock = Lock()


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    address = forwarded.split(",", 1)[0].strip() if forwarded else ""
    if not address and request.client:
        address = request.client.host
    return address or "unknown"


def _expire(history: deque[float], now: float) -> None:
    while history and now - history[0] >= _WINDOW_SECONDS:
        history.popleft()


def _prune(now: float) -> None:
    # Only accepted requests create client windows, so this scan is bounded by
    # the global limit rather than by the number of keys a caller can forge.
    _expire(_global_requests, now)
    for key in [k for k, history in _requests.items() if now - history[-1] >= _WINDOW_SECONDS]:
        del _requests[key]


def _limit_reached(history: deque[float], now: float) -> HTTPException:
    retry_after = max(1, int(_WINDOW_SECONDS - (now - history[0])))
    return HTTPException(
        status_code=429,
        detail="LLM request limit reached; please try again shortly",
        headers={"Retry-After": str(retry_after)},
    )


def enforce_llm_rate_limit(request: Request) -> None:
    settings = get_settings()
    limit = max(1, settings.llm_requests_per_minute)
    global_limit = max(1, settings.llm_global_requests_per_minute)
    now = monotonic()
    key = _client_key(request)
    with _lock:
        _prune(now)
        history = _requests.get(key)
        if history is not None:
            _expire(history, now)
            if len(history) >= limit:
                raise _limit_reached(history, now)
        if len(_global_requests) >= global_limit:
            raise _limit_reached(_global_requests, now)
        _requests.setdefault(key, deque()).append(now)
        _global_requests.append(now)


def reset_rate_limit_state() -> None:
    """Test helper."""
    with _lock:
        _requests.clear()
        _global_requests.clear()
