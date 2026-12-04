"""Scheduler tick: enqueue due maintenance jobs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.session import system_session
from app.jobs.queue import enqueue
from app.models import Organization
from app.utils.logging import get_logger

log = get_logger("scheduler")


_last_retention: datetime | None = None


def run_retention(force: bool = False) -> dict[str, int]:
    """Apply per-organisation retention (at most hourly): old conversations and audit events.

    Settings live in ``organizations.settings["retention"]``: ``conversations_days`` and
    ``audit_days`` (``null`` = keep forever). Deleting conversations cascades to messages,
    citations and feedback.
    """
    global _last_retention
    now = datetime.now(UTC)
    if not force and _last_retention and now - _last_retention < timedelta(hours=1):
        return {}
    _last_retention = now
    from sqlalchemy import delete

    from app.models import AuditEvent, Conversation, Organization
    from app.services.activity import audit

    totals = {"conversations": 0, "audit_events": 0}
    with system_session() as db:
        for org in db.scalars(select(Organization)):
            retention = (org.settings or {}).get("retention") or {}
            conv_days = retention.get("conversations_days")
            audit_days = retention.get("audit_days")
            if conv_days:
                res = db.execute(delete(Conversation).where(Conversation.org_id == org.id, Conversation.updated_at < now - timedelta(days=int(conv_days))))
                totals["conversations"] += res.rowcount or 0
            if audit_days:
                res = db.execute(delete(AuditEvent).where(AuditEvent.org_id == org.id, AuditEvent.created_at < now - timedelta(days=int(audit_days))))
                totals["audit_events"] += res.rowcount or 0
            if conv_days or audit_days:
                from app.services.activity import audit
                audit(db, "retention.applied", org_id=org.id, meta={"conversations_days": conv_days, "audit_days": audit_days})
    if any(totals.values()):
        log.info("retention removed %s", totals)
    return totals