"""Chat (streaming RAG), conversations, sharing, export, feedback, citation previews."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.dependencies import OrgContext, requires, get_db, get_current_user
from app.api.deps import requires_any_scope
from app.api.schemas import Ok, page
from app.models import (
    Chunk,
    Citation,
    Conversation,
    ConversationShare,
    Document,
    Message,
    MessageFeedback,
)
from app.rag.engine import AskOptions, answer_stream
from app.rag.index import SearchFilters
from app.rbac.authorizer import READ, AccessScope
from app.utils.errors import NotFound, PermissionDenied, ValidationFailed

router = APIRouter(tags=["chat"])


class FiltersIn(BaseModel):
    document_ids: list[uuid.UUID] | None = None
    file_types: list[str] | None = None
    tags: list[str] | None = None
    source_types: list[str] | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    metadata: dict[str, Any] | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    conversation_id: uuid.UUID | None = None
    kb_ids: list[uuid.UUID] | None = None
    filters: FiltersIn = FiltersIn()
    retrieval: dict[str, Any] = {}
    provider_id: uuid.UUID | None = None
    model: str | None = None
    regenerate_message_id: uuid.UUID | None = None
    policy: str | None = Field(default=None, pattern="^(strict|balanced|open)$")


_ALLOWED_RETRIEVAL_OVERRIDES = {"mode", "top_k", "rerank", "mmr", "query_expansion", "multi_query", "compression", "fusion", "alpha", "min_score"}


def _prepare(body: AskIn, ctx: OrgContext) -> tuple[Conversation, Message, Message, AskOptions, str]:
    if not ctx.authz.has_anywhere("kb.chat"):
        ctx.require("kb.chat")
    ctx.require("conv.create")
    db = ctx.db
    question = body.question.strip()
    if body.conversation_id:
        conv = db.get(Conversation, body.conversation_id)
        if conv is None or conv.org_id != ctx.org_id or conv.user_id != ctx.user_id:
            raise NotFound("Conversation not found.")
        if body.kb_ids is not None:
            conv.kb_ids = body.kb_ids
    else:
        conv = Conversation(org_id=ctx.org_id, user_id=ctx.user_id, kb_ids=body.kb_ids or [])
        db.add(conv)
        db.flush()
    replaces = None
    if body.regenerate_message_id:
        old = db.get(Message, body.regenerate_message_id)
        if old is None or old.conversation_id != conv.id or old.role != "assistant":
            raise NotFound("Message to regenerate not found.")
        prev_user = db.scalar(select(Message).where(Message.conversation_id == conv.id, Message.role == "user", Message.created_at <= old.created_at).order_by(Message.created_at.desc()).limit(1))
        if prev_user is None:
            raise ValidationFailed("Nothing to regenerate.")
        question = prev_user.content
        user_msg = prev_user
        replaces = old.id
        old.status = "superseded" if old.status == "complete" else old.status
    else:
        user_msg = Message(org_id=ctx.org_id, conversation_id=conv.id, role="user", content=question)
        db.add(user_msg)
        db.flush()
    assistant = Message(org_id=ctx.org_id, conversation_id=conv.id, role="assistant", content="", status="streaming", replaces_id=replaces)
    db.add(assistant)
    db.flush()

    options = AskOptions(
        kb_ids=body.kb_ids,
        filters=SearchFilters(
            document_ids=body.filters.document_ids,
            file_types=body.filters.file_types,
            tags=body.filters.tags,
            source_types=body.filters.source_types,
            created_from=body.filters.created_from,
            created_to=body.filters.created_to,
            metadata=body.filters.metadata,
        ),
        retrieval={k: v for k, v in body.retrieval.items() if k in _ALLOWED_RETRIEVAL_OVERRIDES},
        provider_id=body.provider_id,
        model=body.model,
        policy=body.policy or "strict",
    )

    return conv, user_msg, assistant, options, question


@router.post("/ask", response_model=dict)
async def ask_question(
    body: AskIn,
    ctx: OrgContext = Depends(requires_any_scope("kb.chat")),
) -> dict:
    conv, user_msg, assistant, options, question = _prepare(body, ctx)
    db = ctx.db

    result = None
    async for event in answer_stream(
        principal=ctx.principal,
        org_id=ctx.org_id,
        conversation_id=conv.id,
        assistant_message_id=assistant.id,
        question=question,
        options=options,
    ):
        if event["type"] == "done":
            result = event
            break

    if not result:
        from app.utils.errors import ValidationError
        raise ValidationError("Failed to generate answer.")

    return result


@router.post("/stream")
async def stream_question(
    body: AskIn,
    ctx: OrgContext = Depends(requires_any_scope("kb.chat")),
) -> StreamingResponse:
    conv, user_msg, assistant, options, question = _prepare(body, ctx)
    db = ctx.db

    async def event_generator():
        async for event in answer_stream(
            principal=ctx.principal,
            org_id=ctx.org_id,
            conversation_id=conv.id,
            assistant_message_id=assistant.id,
            question=question,
            options=options,
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.get("/conversations")
def list_conversations(
    org_id: Annotated[uuid.UUID, Depends(get_org_id)],
    current_user: Annotated["User", Depends(get_current_user)],
    db: Session = Depends(get_db),
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[dict]:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()

    query = select(Conversation).where(
        Conversation.org_id == org_id,
        Conversation.user_id == current_user.id,
    ).order_by(Conversation.created_at.desc()).limit(limit).offset(offset)

    conversations = db.scalars(query).all()
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "kb_ids": [str(k) for k in c.kb_ids] if c.kb_ids else [],
            "archived": c.archived,
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in conversations
    ]


@router.post("/conversations", response_model=dict, status_code=201)
def create_conversation(
    body: ConversationCreate,
    org_id: Annotated[uuid.UUID, Depends(get_org_id)],
    current_user: Annotated["User", Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> dict:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope(body.kb_ids)

    if body.kb_ids and not set(body.kb_ids).issubset(scope.readable_kb_ids()):
        raise PermissionDenied("No access to one or more specified knowledge bases")

    conv = Conversation(
        org_id=org_id,
        user_id=current_user.id,
        title=body.title,
        kb_ids=body.kb_ids,
        team_id=body.team_id,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    return {"id": str(conv.id), "title": conv.title, "kb_ids": [str(k) for k in conv.kb_ids]}


@router.get("/conversations/{conv_id}")
def get_conversation(
    conv_id: uuid.UUID,
    org_id: Annotated[uuid.UUID, Depends(get_org_id)],
    current_user: Annotated["User", Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> dict:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()

    conv = db.get(Conversation, conv_id)
    if not conv or conv.org_id != org_id:
        raise NotFound("Conversation not found.")

    if conv.user_id != current_user.id:
        raise PermissionDenied("Not your conversation")

    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(Message.created_at)
    ).all()

    return {
        "id": str(conv.id),
        "title": conv.title,
        "kb_ids": [str(k) for k in conv.kb_ids] if conv.kb_ids else [],
        "archived": conv.archived,
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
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
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }