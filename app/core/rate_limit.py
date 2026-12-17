"""Sliding-window rate limiter middleware.

Tracks request counts per client IP using an in-memory dict.
Returns HTTP 429 when a client exceeds RATE_LIMIT_PER_MINUTE requests/minute.

For production, replace the in-memory store with Redis.
"""

import time
import logging
from collections import defaultdict, deque

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings

logger = logging.getLogger(__name__)

# ip → deque of request timestamps (float, epoch seconds)
_windows: dict[str, deque] = defaultdict(deque)
_WINDOW_SECONDS = 60


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window rate limiter: max N requests per IP per minute."""

    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip rate limiting for health checks
        if request.url.path == "/health":
            return await call_next(request)

        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window = _windows[ip]

        # Drop timestamps older than 60 seconds
        while window and now - window[0] > _WINDOW_SECONDS:
            window.popleft()

        if len(window) >= settings.rate_limit_per_minute:
            logger.warning("rate_limit_exceeded", extra={"ip": ip, "count": len(window)})
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Try again in a minute."},
            )

        window.append(now)
        return await call_next(request)
