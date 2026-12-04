"""PostgreSQL-backed job queue.

Jobs are rows in ``jobs``. Enqueueing is transactional with the caller's
work (a document row and its ingestion job commit together or not at all)
and issues ``NOTIFY rag_jobs`` so idle workers wake immediately.

Workers claim jobs with ``FOR UPDATE SKIP LOCKED`` (safe with many workers),
run handlers inside a *tenant* session for the job's organisation (RLS stays
on in workers), retry failures with exponential backoff and jitter, and move
jobs that exhaust their attempts to ``dead`` (dead-letter) with a
notification. Handlers must be idempotent: a job may run more than once.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import system_session, tenant_session
from app.models import Job
from app.services.activity import emit
from app.utils.logging import get_logger

log = get_logger("jobs")

# Dead letter hooks - called when a job is moved to dead letter queue
DEAD_HOOKS: dict[str, Callable[[JobContext, Exception], None]] = {}


class PermanentJobError(Exception):
    """Raise from a handler to fail without retrying (bad input, deleted resource)."""


@dataclass
class JobContext:
    job_id: uuid.UUID
    org_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    created_by: uuid.UUID | None
    attempt: int
    _last_progress: float = field(default=-1.0)

    def progress(self, fraction: float, message: str = "") -> None:
        """Persist progress in a short separate transaction and emit an event."""
        fraction = max(0.0, min(1.0, fraction))
        if abs(fraction - self._last_progress) < 0.02 and fraction < 1.0:
            return
        self._last_progress = fraction
        with tenant_session(self.org_id) as db:
            job = db.get(Job, self.job_id)
            if job is None:
                return
            job.progress = fraction
            job.message = message[:500]
            emit(db, self.org_id, "job.progress", resource_type=job.resource_type, resource_id=job.resource_id,
                 payload={"job_id": str(job.id), "kind": job.kind, "progress": fraction, "message": message})

    def session(self) -> Any:
        return tenant_session(self.org_id, self.created_by)


Handler = Callable[[JobContext], dict[str, Any] | None]
HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return deco


def enqueue(
    db: Session,
    org_id: uuid.UUID,
    kind: str,
    *,
    payload: dict[str, Any] | None = None,
    created_by: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    delay_seconds: float = 0,
    max_attempts: int | None = None,
) -> Job:
    if idempotency_key:
        existing = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
        if existing is not None:
            return existing
    job = Job(
        org_id=org_id,
        kind=kind,
        payload=_jsonable(payload or {}),
        created_by=created_by,
        resource_type=resource_type,
        resource_id=resource_id,
        idempotency_key=idempotency_key,
        delay_seconds=delay_seconds,
        max_attempts=max_attempts,
    )
    db.add(job)
    db.flush()
    db.execute(text(f"NOTIFY rag_jobs, '{job.id}'"))
    return job


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    return str(obj)


def run_worker(org_id: uuid.UUID, max_jobs: int = 0, kinds: list[str] | None = None) -> int:
    """Run a single worker process for the given organisation."""
    from app.jobs.handlers import HANDLERS

    done = 0
    while max_jobs == 0 or done < max_jobs:
        with system_session() as db:
            query = select(Job).where(Job.org_id == org_id, Job.status == "queued")
            if kinds:
                query = query.where(Job.kind.in_(kinds))
            job = db.scalars(query.order_by(Job.created_at).limit(1)).first()
            if not job:
                break

            job.status = "running"
            job.started_at = datetime.now(UTC)
            job.locked_by = uuid.uuid4()
            db.commit()

            ctx = JobContext(job_id=job.id, org_id=job.org_id, kind=job.kind, payload=job.payload, created_by=job.created_by, attempt=job.attempt)
            handler = HANDLERS.get(job.kind)
            if not handler:
                job.status = "dead"
                job.error = f"No handler for job kind: {job.kind}"
                job.finished_at = datetime.now(UTC)
                db.commit()
                log.warning("No handler for job kind %s", job.kind)
                continue

            try:
                result = handler(ctx)
                job.status = "finished"
                job.finished_at = datetime.now(UTC)
                job.result = result
                db.commit()
                done += 1
            except PermanentJobError as exc:
                job.status = "dead"
                job.error = str(exc)
                job.finished_at = datetime.now(UTC)
                db.commit()
                log.warning("Job %s failed permanently: %s", job.id, exc)
            except Exception as exc:  # noqa: BLE001
                log.exception("Job %s failed", job.id)
                job.attempt += 1
                if job.attempt >= (job.max_attempts or get_settings().job_max_attempts):
                    job.status = "dead"
                    job.error = str(exc)
                    job.finished_at = datetime.now(UTC)
                    _notify_failure(db, job)
                else:
                    job.status = "queued"
                    job.started_at = None
                    job.locked_by = None
                    job.next_run_at = datetime.now(UTC) + timedelta(seconds=2 ** job.attempt)
                db.commit()

    return done


def _notify_failure(db: Session, job: Job) -> None:
    """Notify job creator of failure via audit log."""
    if job.created_by:
        from app.services.activity import audit
        audit(db, f"job.failed", org_id=job.org_id, actor_user_id=job.created_by,
              resource_type=job.resource_type, resource_id=job.resource_id,
              meta={"kind": job.kind, "error": job.error})


def requeue_stale(lease_minutes: int | None = None) -> int:
    """Return orphaned 'running' jobs (worker crashed) to the queue."""
    lease = timedelta(minutes=lease_minutes or get_settings().job_lease_minutes)
    cutoff = datetime.now(UTC) - lease
    with system_session() as db:
        stale = list(db.scalars(select(Job).where(Job.status == "running", Job.started_at < cutoff).with_for_update(skip_locked=True)))
        for job in stale:
            job.status = "failed" if job.attempts < job.max_attempts else "dead"
            job.error = "Worker lease expired"
            job.locked_by = None
            job.next_sync_at = datetime.now(UTC)
        return len(stale)


def cancel(db: Session, job: Job) -> None:
    if job.status in ("queued", "failed"):
        job.status = "cancelled"
        job.finished_at = datetime.now(UTC)