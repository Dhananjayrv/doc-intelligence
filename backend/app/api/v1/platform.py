"""API keys, analytics, conversations."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Date, cast, distinct, func, or_, select

from app.api.deps import OrgContext, get_org_context, requires
from app.api.schemas import Ok
from app.core.netguard import check_url
from app.core.security import decrypt_secret, encrypt_secret, generate_api_key, new_token
from app.jobs.queue import JobContext, PermanentJobError, enqueue, handler
from app.models import (
    ApiKey,
    Conversation,
    Credential,
    Document,
    KnowledgeBase,
    Message,
    MessageFeedback,
    UsageRecord,
    User,
    Workspace,
)
from app.rbac.catalog import ALL_PERMISSIONS
from app.services import billing
from app.utils.errors import NotFound, PermissionDenied, ValidationError

router = APIRouter(tags=["platform"])


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


# ----------------------------------------------------------------------------- API keys


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(min_length=1)
    expires_in_days: int | None = Field(default=90, ge=1, le=730)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=10000)


def _key_out(k: ApiKey) -> dict[str, Any]:
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "created_by": str(k.created_by), "rate_limit_per_minute": k.rate_limit_per_minute, "expires_at": _iso(k.expires_at), "revoked_at": _iso(k.revoked_at), "last_used_at": _iso(k.last_used_at), "created_at": _iso(k.created_at), "active": k.revoked_at is None and (k.expires_at is None or k.expires_at > datetime.now(UTC))}


@router.get("/api-keys")
def list_keys(ctx: OrgContext = Depends(requires("admin.api_keys"))) -> list[dict[str, Any]]:
    stmt = select(ApiKey).where(ApiKey.org_id == ctx.org_id)
    if not ctx.authz.has("admin.audit"):
        stmt = stmt.where(ApiKey.created_by == ctx.user_id)
    return [_key_out(k) for k in ctx.db.scalars(stmt.order_by(ApiKey.created_at.desc()))]


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyIn, ctx: OrgContext = Depends(requires("admin.api_keys"))) -> dict[str, Any]:
    if ctx.principal.api_key_id:
        raise PermissionDenied("API keys cannot create API keys.")
    unknown = set(body.scopes) - ALL_PERMISSIONS
    if unknown:
        raise ValidationError(f"Unknown scopes: {sorted(unknown)}")
    ctx.authz.load()
    if not set(body.scopes) <= ctx.authz.org_perms:
        raise PermissionDenied("Keys cannot carry permissions you do not hold.", details={"missing": sorted(set(body.scopes) - ctx.authz.org_perms)})
    full, prefix, digest = generate_api_key()
    k = ApiKey(org_id=ctx.org_id, name=body.name, prefix=prefix, key_hash=digest, scopes=sorted(set(body.scopes)), created_by=ctx.user_id, rate_limit_per_minute=body.rate_limit_per_minute,
               expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None)
    ctx.db.add(k)
    ctx.db.flush()
    ctx.audit("api_key.create", resource_type="api_key", resource_id=k.id, meta={"name": k.name, "scopes": k.scopes})
    ctx.db.commit()
    return {**_key_out(k), "key": full, "notice": "Copy this key now. It will not be shown again."}


@router.delete("/api-keys/{key_id}", response_model=Ok)
def revoke_key(key_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.api_keys"))) -> Ok:
    k = ctx.db.get(ApiKey, key_id)
    if k is None or k.org_id != ctx.org_id:
        return Ok()
    k.revoked_at = datetime.now(UTC)
    ctx.db.commit()
    return Ok()


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


# ----------------------------------------------------------------------------- Search


@router.get("/search")
def search(q: str, limit: int = 10, ctx: OrgContext = Depends(requires("org.view"))) -> dict[str, Any]:
    from app.rag.engine import answer_stream
    from app.models import KnowledgeBase
    from sqlalchemy import select

    if not q.strip():
        return {"results": []}

    scope = ctx.authz.access_scope()
    kbs = list(ctx.db.scalars(select(KnowledgeBase).where(KnowledgeBase.org_id == ctx.org_id, KnowledgeBase.id.in_(scope.readable_kb_ids()))))

    if not kbs:
        return {"results": []}

    from app.rag.index import SearchFilters
    from app.rag.retrieval import EmbeddingSpace, merge_retrieval_config, retrieve
    from app.llm.registry import resolve_embedder

    spaces = []
    for kb in kbs:
        cfg = kb.embedding_config or {"provider": "sentence-transformers", "model": "all-MiniLM-L6-v2", "dim": 384}
        embedder = resolve_embedder(ctx.db, ctx.org_id, cfg)
        spaces.append(EmbeddingSpace(embedder=embedder, kb_ids=[kb.id]))

    result = retrieve(ctx.db, scope, spaces, q, merge_retrieval_config(), user_id=ctx.user_id)

    return {"results": [{"source": r.title, "score": r.score, "content": r.content[:200]} for r in result.items]}


# ----------------------------------------------------------------------------- Analytics


@router.get("/analytics/usage")
def usage_analytics(days: int = 30, ctx: OrgContext = Depends(requires("admin.audit"))) -> dict[str, Any]:
    from datetime import UTC, datetime, timedelta
    from sqlalchemy import func

    since = datetime.now(UTC) - timedelta(days=days)
    total = ctx.db.scalar(select(func.count(UsageRecord.id)).where(UsageRecord.created_at >= since)) or 0
    tokens_in = ctx.db.scalar(select(func.sum(UsageRecord.tokens_in)).where(UsageRecord.created_at >= since)) or 0
    tokens_out = ctx.db.scalar(select(func.sum(UsageRecord.tokens_out)).where(UsageRecord.created_at >= since)) or 0
    cost = ctx.db.scalar(select(func.sum(UsageRecord.cost_usd)).where(UsageRecord.created_at >= since)) or 0.0

    by_mode = dict(ctx.db.execute(select(UsageRecord.kind, func.count(UsageRecord.id)).where(UsageRecord.created_at >= since).group_by(UsageRecord.kind)).all())
    by_provider = dict(ctx.db.execute(select(UsageRecord.provider, func.count(UsageRecord.id)).where(UsageRecord.created_at >= since).group_by(UsageRecord.provider)).all())

    return {"total_requests": total, "tokens_in": int(tokens_in), "tokens_out": int(tokens_out), "cost_usd": float(cost), "by_mode": by_mode, "by_provider": by_provider}


# ----------------------------------------------------------------------------- Conversation management


@router.get("/conversations")
def list_conversations(limit: int = 50, offset: int = 0, ctx: OrgContext = Depends(requires("org.view"))) -> list[dict]:
    from app.models import Conversation
    from sqlalchemy import select

    convs = ctx.db.scalars(
        select(Conversation).where(Conversation.org_id == ctx.org_id, Conversation.user_id == ctx.user_id)
        .order_by(Conversation.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return [{"id": str(c.id), "title": c.title, "archived": c.archived, "created_at": _iso(c.created_at), "updated_at": _iso(c.updated_at)} for c in convs]


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: uuid.UUID, ctx: OrgContext = Depends(requires("org.view"))) -> dict:
    from app.models import Conversation, Message
    from sqlalchemy import select

    conv = ctx.db.get(Conversation, conv_id)
    if not conv or conv.org_id != ctx.org_id or conv.user_id != ctx.user_id:
        from app.utils.errors import NotFound
        raise NotFound("Conversation not found")

    messages = ctx.db.scalars(
        select(Message).where(Message.conversation_id == conv_id).order_by(Message.created_at)
    ).all()

    return {
        "id": str(conv.id),
        "title": conv.title,
        "kb_ids": [str(k) for k in conv.kb_ids] if conv.kb_ids else [],
        "archived": conv.archived,
        "created_at": _iso(conv.created_at),
        "updated_at": _iso(conv.updated_at),
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "status": m.status,
                "provider": m.provider,
                "model": m.model,
                "tokens_in": m.tokens_in,
                "tokens_out": m.tokens_out,
                "retrieval_ms": m.retrieval_ms,
                "generation_ms": m.generation_ms,
                "confidence": m.confidence,
                "grounded": m.grounded,
                "meta": m.meta,
                "created_at": _iso(m.created_at),
            }
            for m in messages
        ],
    }


@router.delete("/conversations/{conv_id}", response_model=Ok)
def delete_conversation(conv_id: uuid.UUID, ctx: OrgContext = Depends(requires("org.view"))) -> Ok:
    from app.models import Conversation
    conv = ctx.db.get(Conversation, conv_id)
    if not conv or conv.org_id != ctx.org_id or conv.user_id != ctx.user_id:
        from app.utils.errors import NotFound
        raise NotFound("Conversation not found")
    ctx.db.delete(conv)
    ctx.db.commit()
    return Ok()


# ----------------------------------------------------------------------------- Billing


@router.get("/billing")
def billing_info(ctx: OrgContext = Depends(requires("admin.billing"))) -> dict:
    return billing.get_info(ctx.db, ctx.org_id)


# ----------------------------------------------------------------------------- Onboarding


@router.get("/onboarding/status")
def onboarding_status(ctx: OrgContext = Depends(requires("org.view"))) -> dict:
    from app.models import KnowledgeBase
    from sqlalchemy import select, func

    kb_count = ctx.db.scalar(select(func.count(KnowledgeBase.id)).where(KnowledgeBase.org_id == ctx.org_id)) or 0
    return {"kb_count": kb_count, "has_api_key": False, "has_provider": False}