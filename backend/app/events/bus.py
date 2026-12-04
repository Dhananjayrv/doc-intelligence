"""Event bus for publishing domain events.

This is a minimal implementation for bootstrap. In production, this would
integrate with a message broker (Redis, Kafka, etc.) for webhook delivery
and async processing.
"""

from __future__ import annotations

from typing import Any


async def publish(
    event_type: str,
    payload: dict[str, Any],
    *,
    org_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """Publish an event to the event bus.

    This is a no-op implementation for bootstrap. In production, this would
    publish to Redis streams, Kafka, or another message broker.
    """
    # No-op for bootstrap - events are stored in ActivityEvent table
    pass


def publish_sync(
    event_type: str,
    payload: dict[str, Any],
    *,
    org_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """Synchronous version of publish for use in non-async contexts."""
    # No-op for bootstrap
    pass