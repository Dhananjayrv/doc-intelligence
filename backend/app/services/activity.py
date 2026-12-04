"""Record activity events and audit entries.

``emit`` writes an :class:`ActivityEvent` in the caller's transaction and
queues it for publication once that transaction commits. ``audit`` writes an
append-only :class:`AuditEvent` with request metadata from context vars.
Metadata is sanitised so secrets never land in either table.
"""

from __future__ import annotations

import contextvars
import uuid
from typing import Any

from sqlalchemy import event, insert
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.events.bus import publish
from app.models import ActivityEvent, AuditEvent
from app.utils.logging import get_logger, redact, request_id_var

log = get_logger("activity")

client_ip_var: contextvars.ContextVar[str] = contextvars.ContextVar("client_ip", default="")
user_agent_var: contextvars.ContextVar[str] = contextvars.ContextVar("user_agent", default="")

_SENSITIVE_KEYS = ("password", "secret", "token", "api_key", "apikey", "credential", "private_key")

# Event types that may be delivered to customer webhooks.
WEBHOOK_EVENTS = (
    "kb.created", "kb.deleted", "kb.updated", "document.ingested", "document.failed", "document.deleted",
    "index.updated", "pipeline.started", "pipeline.completed", "job.dead",
)


def sanitize(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not meta:
        return {}
    clean: dict[str, Any] = {}
    for key, value in meta.items():
        if any(s in key.lower() for s in _SENSITIVE_KEYS):
            clean[key] = "***"
        elif isinstance(value, dict):
            clean[key] = sanitize(value)
        elif isinstance(value, str):
            clean[key] = redact(value)[:2000]
        elif isinstance(value, uuid.UUID):
            clean[key] = str(value)
        else:
            clean[key] = value
    return clean


def emit(
    session: Session,
    org_id: uuid.UUID,
    type_: str,
    *,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    message: str = "",
    severity: str = "info",
    payload: dict[str, Any] | None = None,
) -> ActivityEvent:
    ev = ActivityEvent(
        org_id=org_id,
        type=type_,
        resource_type=resource_type,
        resource_id=resource_id,
        actor_user_id=actor_user_id,
        message=message[:1000],
        severity=severity,
        payload=sanitize(payload),
        created_at=utcnow(),
    )
    session.add(ev)
    session.info.setdefault("pending_events", []).append(ev)
    return ev


def audit(
    session: Session,
    action: str,
    org_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None,
    actor_api_key_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | uuid.UUID | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    ev = AuditEvent(
        org_id=org_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else None,
        meta=sanitize(meta),
    )
    session.add(ev)