"""Small in-memory guard for optional, cost-bearing LLM routes.

This is intentionally dependency-free and suitable for the single-instance
research deployment. A multi-instance production service should replace it
with a shared rate limiter such as Redis.
"""
from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

from api.core.config import get_settings


_WINDOW_SECONDS = 60.0
_requests: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    address = forwarded.split(",", 1)[0].strip() if forwarded else ""
    if not address and request.client:
        address = request.client.host
    return address or "unknown"


def enforce_llm_rate_limit(request: Request) -> None:
    limit = max(1, get_settings().llm_requests_per_minute)
    now = monotonic()
    key = _client_key(request)
    with _lock:
        history = _requests[key]
        while history and now - history[0] >= _WINDOW_SECONDS:
            history.popleft()
        if len(history) >= limit:
            retry_after = max(1, int(_WINDOW_SECONDS - (now - history[0])))
            raise HTTPException(
                status_code=429,
                detail="LLM request limit reached; please try again shortly",
                headers={"Retry-After": str(retry_after)},
            )
        history.append(now)


def reset_rate_limit_state() -> None:
    """Test helper."""
    with _lock:
        _requests.clear()
