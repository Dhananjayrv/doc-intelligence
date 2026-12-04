"""Rate limiting utilities."""

from __future__ import annotations

from app.core.ratelimit import RateLimiter


# Global rate limiter instances
_rate_limiters = {}


class RateLimiterWrapper:
    """Wrapper around RateLimiter to provide check method."""

    def __init__(self, limiter_type: str):
        self.limiter = RateLimiter()
        self.type = limiter_type

    async def check(self, key: str, limit: int, window: float):
        """Check if request is allowed under rate limit."""
        from types import SimpleNamespace

        allowed = self.limiter.allow(key, limit, window)
        remaining = self.limiter.remaining(key, limit, window)
        reset_at = window  # Simplified

        return SimpleNamespace(
            allowed=allowed,
            remaining=remaining,
            reset_at=reset_at
        )


def get_rate_limiter(limiter_type: str):
    """Get a rate limiter instance by type."""
    if limiter_type not in _rate_limiters:
        _rate_limiters[limiter_type] = RateLimiterWrapper(limiter_type)
    return _rate_limiters[limiter_type]