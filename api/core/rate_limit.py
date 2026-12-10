"""Small in-memory guard for optional, cost-bearing LLM routes.

This is intentionally dependency-free and suitable for the single-instance
research deployment. A multi-instance production service should replace it
with a shared rate limiter such as Redis.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from ipaddress import ip_address
from secrets import compare_digest
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

from api.core.config import get_settings


_WINDOW_SECONDS = 60.0
# Set only by the Next.js proxy (web/app/api/backend/[...path]/route.ts), which
# drops any client-supplied copy first.
CLIENT_IP_HEADER = "x-thaiball-client-ip"
_requests: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()

# Thailand has no daylight saving time, so a fixed offset is exact and avoids
# depending on a tz database being installed.
_BANGKOK = timezone(timedelta(hours=7), "Asia/Bangkok")
DAILY_LLM_CAP_REASON = "daily_llm_cap_reached"
_daily_day: date | None = None
_daily_count = 0


def _from_trusted_proxy(request: Request) -> bool:
    configured = get_settings().deployment_api_token
    if not configured:
        return False
    supplied = request.headers.get("x-deployment-token", "")
    return compare_digest(supplied.encode("utf-8"), configured.encode("utf-8"))


def _client_key(request: Request) -> str:
    """Rate-limit key that a client cannot change by sending headers.

    X-Forwarded-For is never read: its first entry is whatever the client
    sent. The proxy-supplied client IP is used only when the request carries
    the deployment token, i.e. it came through the Next.js proxy. Otherwise
    (local runs without a proxy) the socket address is used.
    """
    if _from_trusted_proxy(request):
        try:
            return str(ip_address(request.headers.get(CLIENT_IP_HEADER, "").strip()))
        except ValueError:
            pass
    address = request.client.host if request.client else ""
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


def _now() -> datetime:
    return datetime.now(_BANGKOK)


def reserve_daily_llm_call() -> bool:
    """Count one request against the shared daily LLM cap.

    Every LLM route (chat, explain, report) shares one counter for all
    clients. The day follows Asia/Bangkok time. Returns False once the cap is
    used up; the caller must then answer without calling Gemini. The counter
    lives in memory, so it also resets on restart, which is acceptable for the
    single-instance demo deployment.
    """
    global _daily_day, _daily_count
    cap = max(0, get_settings().llm_daily_request_cap)
    today = _now().astimezone(_BANGKOK).date()
    with _lock:
        if _daily_day != today:
            _daily_day = today
            _daily_count = 0
        if _daily_count >= cap:
            return False
        _daily_count += 1
        return True


def reset_rate_limit_state() -> None:
    """Test helper."""
    global _daily_day, _daily_count
    with _lock:
        _requests.clear()
        _daily_day = None
        _daily_count = 0
