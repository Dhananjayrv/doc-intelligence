"""Rate limiting utilities for LLM providers."""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock
from typing import Any


class RateLimiter:
    """Simple in-memory rate limiter with token bucket algorithm."""

    def __init__(self):
        self._buckets: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def allow(self, key: str, max_requests: int, window_seconds: float) -> bool:
        """Check if request is allowed under rate limit."""
        now = time.time()
        window_start = now - window_seconds

        with self._lock:
            # Clean old entries
            self._buckets[key] = [t for t in self._buckets[key] if t > window_start]

            if len(self._buckets[key]) < max_requests:
                self._buckets[key].append(now)
                return True
            return False

    def remaining(self, key: str, max_requests: int, window_seconds: float) -> int:
        """Get remaining requests in current window."""
        now = time.time()
        window_start = now - window_seconds

        with self._lock:
            self._buckets[key] = [t for t in self._buckets[key] if t > window_start]
            return max(0, max_requests - len(self._buckets[key]))


# Global rate limiter instance
_rate_limiter = RateLimiter()


def enforce(
    key: str,
    max_requests: int,
    window_seconds: float,
    *,
    raise_on_limit: bool = True,
) -> bool:
    """
    Enforce rate limit for a given key.

    Args:
        key: Rate limit key (e.g., "org:123:provider:openai")
        max_requests: Maximum requests allowed in window
        window_seconds: Time window in seconds
        raise_on_limit: Whether to raise exception when limit exceeded

    Returns:
        True if request is allowed

    Raises:
        Exception: If rate limit exceeded and raise_on_limit is True
    """
    allowed = _rate_limiter.allow(key, max_requests, window_seconds)

    if not allowed and raise_on_limit:
        remaining = _rate_limiter.remaining(key, max_requests, 60)
        raise Exception(f"Rate limit exceeded. Try again later. Remaining: {remaining}")

    return allowed


def get_remaining(key: str, max_requests: int, window_seconds: float) -> int:
    """Get remaining requests in current window."""
    return _rate_limiter.remaining(key, max_requests, window_seconds)