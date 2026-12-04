"""Platform super-administration.

Platform administrators manage tenants, users, plans and system health. They
do NOT get access to customer content: these endpoints return metadata and
counts only. Reading an organisation's knowledge requires an owner-approved,
time-boxed support grant (see ``/support-access``), and every such access is
audited.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import platform_admin
from app.api.schemas import Ok, page
from app.db.session import system_session
from app.models import (
    AIProviderConfig,
    AuditEvent,
    Chunk,
    Document,
    Job,
    KnowledgeBase,
    Membership,
    Organization,
    UsageRecord,
    User,
)
from app.rbac.authorizer import Principal
from app.services.activity import audit
from app.services.auth_service import revoke_all_sessions
from app.utils.errors import NotFound, ValidationError

router = APIRouter(prefix="/admin", tags=["platform admin"])


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


@router.get("/organizations")
def organizations(q: str | None = None, limit: int = 50, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(Organization)
        if q:
            stmt = stmt.where(or_(Organization.name.ilike(f"%{q}%"), Organization.slug.ilike(f"%{q}%")))
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        orgs = list(db.scalars(stmt.order_by(Organization.created_at.desc()).limit(min(limit, 200)).offset(offset)))
        ids = [o.id for o in orgs]
        members = dict(db.execute(select(Membership.org_id, func.count()).where(Membership.org_id.in_(ids)).group_by(Membership.org_id)).all())
        kbs = dict(db.execute(select(KnowledgeBase.org_id, func.count()).where(KnowledgeBase.org_id.in_(ids)).group_by(KnowledgeBase.org_id)).all())
        docs = {o: (int(n), int(s)) for o, n, s in db.execute(select(Document.org_id, func.count(), func.coalesce(func.sum(Document.size_bytes), 0)).where(Document.org_id.in_(ids)).group_by(Document.org_id))}
        items = [{"id": str(o.id), "name": o.name, "slug": o.slug, "status": o.status, "created_at": _iso(o.created_at), "members": members.get(o.id, 0), "knowledge_bases": kbs.get(o.id, 0), "documents": docs.get(o.id, (0, 0))[0], "storage_bytes": docs.get(o.id, (0, 0))[1]} for o in orgs]
    return page(items, total, limit, offset)


class OrgAdminUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|suspended|deactivated)$")


@router.patch("/organizations/{org_id}", response_model=Ok)
def update_organization(org_id: uuid.UUID, body: OrgAdminUpdate, admin: tuple[Principal, Session] = Depends(platform_admin)) -> Ok:
    principal = admin[0]
    with system_session() as db:
        org = db.get(Organization, org_id)
        if org is None:
            raise NotFound("Organization not found.")
        if body.status:
            org.status = body.status
        audit(db, "platform.org_update", org_id=None, actor_user_id=principal.user_id, actor_email=principal.email, resource_type="organization", resource_id=org_id, meta=body.model_dump(exclude_none=True))
    return Ok()


@router.get("/users")
def users(q: str | None = None, limit: int = 50, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(User)
        if q:
            stmt = stmt.where(or_(User.email.ilike(f"%{q}%"), User.full_name.ilike(f"%{q}%")))
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        users = list(db.scalars(stmt.order_by(User.created_at.desc()).limit(min(limit, 200)).offset(offset)))
        return page([{"id": str(u.id), "email": u.email, "full_name": u.full_name, "status": u.status, "is_platform_admin": u.is_platform_admin, "created_at": _iso(u.created_at)} for u in users], total, limit, offset)


@router.get("/organizations/{org_id}/knowledge-bases")
def org_knowledge_bases(org_id: uuid.UUID, limit: int = 50, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(KnowledgeBase).where(KnowledgeBase.org_id == org_id)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        kbs = list(db.scalars(stmt.order_by(KnowledgeBase.name).limit(min(limit, 200)).offset(offset)))
        return page([{"id": str(k.id), "name": k.name, "status": k.status, "documents": k.chunk_count} for k in kbs], total, limit, offset)


@router.get("/organizations/{org_id}/documents")
def org_documents(org_id: uuid.UUID, limit: int = 50, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(Document).where(Document.org_id == org_id)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        docs = list(db.scalars(stmt.order_by(Document.created_at.desc()).limit(min(limit, 200)).offset(offset)))
        return page([{"id": str(d.id), "title": d.title, "filename": d.filename, "status": d.status, "chunks": d.chunk_count, "size_bytes": d.size_bytes} for d in docs], total, limit, offset)


@router.get("/organizations/{org_id}/jobs")
def org_jobs(org_id: uuid.UUID, limit: int = 50, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(Job).where(Job.org_id == org_id)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        jobs = list(db.scalars(stmt.order_by(Job.created_at.desc()).limit(min(limit, 200)).offset(offset)))
        return page([{"id": str(j.id), "kind": j.kind, "status": j.status, "progress": j.progress, "message": j.message, "created_at": _iso(j.created_at)} for j in jobs], total, limit, offset)


@router.get("/organizations/{org_id}/audit")
def org_audit(org_id: uuid.UUID, limit: int = 100, offset: int = 0, admin: tuple[Principal, Session] = Depends(platform_admin)) -> dict[str, Any]:
    with system_session() as db:
        stmt = select(AuditEvent).where(AuditEvent.org_id == org_id).order_by(AuditEvent.created_at.desc())
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        events = list(db.scalars(stmt.limit(min(limit, 500)).offset(offset)))
        return page([{"id": e.id, "action": e.action, "actor_email": e.actor_email, "resource_type": e.resource_type, "outcome": e.outcome, "created_at": _iso(e.created_at)} for e in events], total, limit, offset)


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None