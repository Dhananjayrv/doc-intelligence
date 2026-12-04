"""AI provider configuration."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from app.api.dependencies import OrgContext, requires
from app.config import get_settings
from app.llm.registry import EMBEDDING_ONLY_KINDS, KEYLESS_KINDS, PROVIDER_LABELS, available_models
from app.models import AIProviderConfig
from app.rbac.authorizer import MANAGE, READ
from app.services.activity import emit
from app.utils.errors import NotAvailable, NotFound, PermissionDenied, ValidationError

router = APIRouter()


class ProviderIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: str
    base_url: str | None = Field(default=None, max_length=1000)
    api_key: str | None = Field(default=None, max_length=4096)
    models: list[dict[str, Any]] = []
    default_model: str | None = None
    default_embedding_model: str | None = None
    settings: dict[str, Any] = {}
    enabled: bool = True
    is_default: bool = False


class ProviderUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    models: list[dict[str, Any]] | None = None
    default_model: str | None = None
    default_embedding_model: str | None = None
    settings: dict[str, Any] | None = None
    enabled: bool | None = None
    is_default: bool | None = None


_SETTING_KEYS = {"temperature", "max_tokens", "timeout_s", "max_retries", "rpm_limit", "monthly_token_limit", "context_window", "api_version", "region", "access_key_id", "fallback_provider_id", "think", "num_ctx", "repeat_penalty", "workspace_id", "no_stream_usage", "effort"}


def _provider_out(p: "AIProviderConfig", can_manage: bool) -> dict[str, Any]:
    from app.llm.registry import EMBEDDING_ONLY_KINDS, KEYLESS_KINDS, PROVIDER_LABELS, available_models
    return {
        "id": str(p.id), "name": p.name, "kind": p.kind, "kind_label": PROVIDER_LABELS.get(p.kind, p.kind), "base_url": p.base_url if can_manage else None,
        "has_credentials": p.credential_id is not None, "models": p.models, "default_model": p.default_model, "default_embedding_model": p.default_embedding_model,
        "settings": {k: v for k, v in (p.settings or {}).items() if k in _SETTING_KEYS} if can_manage else {}, "enabled": p.enabled, "is_default": p.is_default,
        "status": p.status, "last_checked_at": p.last_checked_at.isoformat() if p.last_checked_at else None, "last_error": p.last_error if can_manage else None,
        "suggested_models": [m["id"] for m in p.models or [] if m.get("id")] or available_models(p.kind),
        "models_refreshed_at": (p.settings or {}).get("models_refreshed_at"),
    }


router = APIRouter()


@router.get("/ai/provider-kinds")
def provider_kinds(ctx: OrgContext = Depends(requires("org.view"))) -> list[dict[str, Any]]:
    from app.llm.registry import EMBEDDING_ONLY_KINDS, KEYLESS_KINDS, PROVIDER_LABELS, available_models
    return [{"kind": k, "label": v, "keyless": k in KEYLESS_KINDS, "embedding_only": k in EMBEDDING_ONLY_KINDS, "suggested_models": available_models(k)} for k, v in PROVIDER_LABELS.items()]


@router.get("/ai/providers")
def list_providers(ctx: OrgContext = Depends(requires("org.view"))) -> list[dict[str, Any]]:
    manage = ctx.authz.has("admin.ai_providers")
    from app.models import AIProviderConfig
    from sqlalchemy import select
    return [_provider_out(p, manage) for p in ctx.db.scalars(select(AIProviderConfig).where(AIProviderConfig.org_id == ctx.org_id).order_by(AIProviderConfig.is_default.desc(), AIProviderConfig.name))]


def _validate_url(kind: str, url: str | None) -> None:
    from app.core.netguard import check_url
    if url:
        check_url(url, purpose="ai_endpoint")
    elif kind in ("azure_openai", "vllm", "openai_compatible", "custom"):
        from app.utils.errors import ValidationError
        from app.llm.registry import PROVIDER_LABELS
        raise ValidationError(f"{PROVIDER_LABELS[kind]} needs an endpoint URL.")


def _set_key(ctx: "OrgContext", p: "AIProviderConfig", key: str | None) -> None:
    from app.core.security import encrypt_secret
    from app.models import Credential
    from datetime import UTC, datetime
    if not key:
        return
    if p.credential_id:
        cred = ctx.db.get(Credential, p.credential_id)
        if cred:
            cred.ciphertext, cred.rotated_at = encrypt_secret(key), datetime.now(UTC)
            return
    cred = Credential(org_id=ctx.org_id, kind=f"ai:{p.kind}", ciphertext=encrypt_secret(key), created_by=ctx.user_id)
    ctx.db.add(cred)
    ctx.db.flush()
    p.credential_id = cred.id


@router.post("/ai/providers", status_code=201)
def create_provider(body: "ProviderIn", ctx: OrgContext = Depends(requires("admin.ai_providers"))) -> dict[str, Any]:
    from app.models import AIProviderConfig
    from app.utils.errors import ValidationError
    from app.llm.registry import PROVIDER_LABELS, KEYLESS_KINDS
    if body.kind not in PROVIDER_LABELS:
        raise ValidationError("Unknown provider kind.")
    if body.kind not in KEYLESS_KINDS and not body.api_key:
        raise ValidationError(f"{PROVIDER_LABELS[body.kind]} needs an API key.")
    from app.core.netguard import check_url
    _validate_url(body.kind, body.base_url)
    if body.is_default:
        from sqlalchemy import update
        ctx.db.execute(update(AIProviderConfig).where(AIProviderConfig.org_id == ctx.org_id).values(is_default=False))
    from app.models import AIProviderConfig
    p = AIProviderConfig(org_id=ctx.org_id, name=body.name.strip(), kind=body.kind, base_url=body.base_url, models=body.models, default_model=body.default_model,
                         default_embedding_model=body.default_embedding_model, settings={k: v for k, v in body.settings.items() if k in _SETTING_KEYS}, enabled=body.enabled, is_default=body.is_default)
    ctx.db.add(p)
    ctx.db.flush()
    _set_key(ctx, p, body.api_key)
    ctx.audit("ai_provider.create", resource_type="ai_provider", resource_id=p.id, meta={"kind": p.kind, "name": p.name})
    emit(ctx.db, ctx.org_id, "ai_provider.created", resource_type="ai_provider", resource_id=p.id, actor_user_id=ctx.user_id, message=f"AI provider '{p.name}' added")
    ctx.db.commit()
    return _provider_out(p, True)


def _get_provider(ctx: "OrgContext", pid: uuid.UUID) -> "AIProviderConfig":
    from app.models import AIProviderConfig
    from app.utils.errors import NotFound
    p = ctx.db.get("AIProviderConfig", pid)
    if p is None or p.org_id != ctx.org_id:
        raise NotFound("Provider not found.")
    return p


@router.patch("/ai/providers/{provider_id}")
def update_provider(provider_id: uuid.UUID, body: "ProviderUpdate", ctx: OrgContext = Depends(requires("admin.ai_providers"))) -> dict[str, Any]:
    from app.utils.errors import ValidationError
    from app.core.netguard import check_url
    p = _get_provider(ctx, provider_id)
    data = body.model_dump(exclude_unset=True)
    if "base_url" in data:
        check_url(data["base_url"], purpose="ai_endpoint")
    if data.get("is_default"):
        from sqlalchemy import update
        ctx.db.execute(update("AIProviderConfig").where("AIProviderConfig".org_id == ctx.org_id).values(is_default=False))
    for key in ("name", "base_url", "models", "default_model", "default_embedding_model", "enabled", "is_default"):
        if key in data:
            setattr(p, key, data[key])
    if data.get("settings") is not None:
        merged = {**(p.settings or {}), **{k: v for k, v in data["settings"].items() if k in _SETTING_KEYS}}
        p.settings = {k: v for k, v in merged.items() if v is not None}
    _set_key(ctx, p, data.get("api_key"))
    ctx.audit("ai_provider.update", resource_type="ai_provider", resource_id=p.id, meta={k: v for k, v in data.items() if k != "api_key"})
    ctx.db.commit()
    return _provider_out(p, True)


@router.delete("/ai/providers/{provider_id}", response_model=dict)
def delete_provider(provider_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.ai_providers"))) -> dict:
    from app.utils.errors import NotFound
    p = ctx.db.get("AIProviderConfig", provider_id)
    if p is None or p.org_id != ctx.org_id:
        raise NotFound("Provider not found.")
    if p.credential_id:
        from app.models import Credential
        cred = ctx.db.get(Credential, p.credential_id)
        if cred:
            ctx.db.delete(cred)
    ctx.db.delete(p)
    ctx.audit("ai_provider.delete", resource_type="ai_provider", resource_id=provider_id)
    ctx.db.commit()
    return {"ok": True}


@router.post("/ai/providers/{provider_id}/health")
def provider_health(provider_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.ai_providers"))) -> dict[str, Any]:
    from app.llm.registry import EMBEDDING_ONLY_KINDS, resolve_llm
    p = _get_provider(ctx, provider_id)
    if p.kind in EMBEDDING_ONLY_KINDS:
        try:
            emb = resolve_embedder(ctx.db, ctx.org_id, {"provider": p.kind, "model": p.default_embedding_model, "provider_id": str(p.id)})
            emb.embed_query("health check")
            ok, latency, err = True, 0.0, None
        except Exception as exc:
            ok, latency, err = False, 0.0, getattr(exc, "message", str(exc))[:300]
    else:
        ok, latency, err = _instantiate(ctx.db, p, None).health()
    p.status, p.last_checked_at, p.last_error = ("healthy" if ok else "failed"), datetime.now(UTC), err
    emit(ctx.db, ctx.org_id, "ai_provider.health", resource_type="ai_provider", resource_id=p.id, severity="success" if ok else "error", message=f"{p.name}: {'healthy' if ok else err}", payload={"latency_ms": round(latency, 1)})
    ctx.db.commit()
    return {"ok": ok, "latency_ms": round(latency, 1), "error": err}


@router.get("/ai/platform-default")
def platform_default(ctx: OrgContext = Depends(requires("org.view"))) -> dict[str, Any]:
    """Which model answers when this organisation has no enabled chat provider of its own."""
    from app.llm.registry import platform_fallback
    llm = platform_fallback(ctx.org)
    return {"available": llm is not None, "provider": llm.kind if llm else None, "model": llm.provider.model if llm else None}


@router.get("/ai/providers/{provider_id}/models")
def provider_models(provider_id: uuid.UUID, refresh: bool = False, ctx: OrgContext = Depends(requires("admin.ai_providers"))) -> list[str]:
    """Models the provider offers right now (live), stored as this provider's suggestions."""
    from app.llm import catalog
    from app.utils.errors import NotAvailable
    p = _get_provider(ctx, provider_id)
    try:
        models = catalog.discover(ctx.db, p, force=refresh)
    except NotAvailable:
        return [m.get("id") for m in p.models or [] if m.get("id")] or available_models(p.kind)
    catalog.store(p, models)
    ctx.db.commit()
    return models


def _instantiate(ctx_db, provider, credential):
    from app.llm.factory import _instantiate
    return _instantiate(ctx_db, provider, credential)