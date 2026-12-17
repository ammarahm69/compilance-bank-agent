"""Daily token budget tracker.

Keeps a running total of tokens consumed today. When the budget is
exhausted, LLM calls are blocked and complaints are routed to human review.

State is in-memory — resets on process restart or at UTC midnight.
For multi-process deployments, replace with a Redis counter.
"""

import logging
from datetime import date, datetime, timezone
from threading import Lock

from app.core.config import settings

logger = logging.getLogger(__name__)


class TokenBudget:
    """Thread-safe daily token counter."""

    def __init__(self, daily_limit: int) -> None:
        self._limit = daily_limit
        self._used: int = 0
        self._day: date = datetime.now(timezone.utc).date()
        self._lock = Lock()

    def _reset_if_new_day(self) -> None:
        today = datetime.now(timezone.utc).date()
        if today != self._day:
            self._used = 0
            self._day = today

    def consume(self, tokens: int) -> None:
        """Record *tokens* as consumed."""
        with self._lock:
            self._reset_if_new_day()
            self._used += tokens
            logger.info(
                "token_budget",
                extra={"used": self._used, "limit": self._limit, "remaining": self.remaining},
            )

    @property
    def remaining(self) -> int:
        with self._lock:
            self._reset_if_new_day()
            return max(0, self._limit - self._used)

    @property
    def exceeded(self) -> bool:
        return self.remaining == 0

    @property
    def used(self) -> int:
        with self._lock:
            self._reset_if_new_day()
            return self._used


# Module-level singleton
token_budget = TokenBudget(daily_limit=settings.daily_token_budget)
