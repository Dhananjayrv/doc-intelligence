"""Document endpoints: upload, list, reprocess, download, delete."""

from typing import Annotated, List
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user, get_org_id
from app.models import Document, KnowledgeBase
from app.rbac.authorizer import Authorizer, Principal
from app.utils.errors import PermissionDeniedError, ValidationError
from app.jobs.handlers import enqueue_ingest_document

router = APIRouter()


# --- Schemas ---

class DocumentOut(BaseModel):
    id: str
    kb_id: str
    title: str
    filename: str
    ext: str
    mime_type: str
    size_bytes: int
    status: str
    parser: str
    page_count: int | None
    char_count: int
    chunk_count: int
    token_count: int
    language: str | None
    tags: List[str]
    source_type: str
    source_id: str | None
    source_ref: str | None
    source_url: str | None
    acl_mode: str
    error: str | None
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class DocumentReprocess(BaseModel):
    force: bool = False


# --- Routes ---

router = APIRouter()


def _get_kb_or_404(db: Session, org_id: UUID, kb_id: UUID):
    from app.models import KnowledgeBase
    kb = db.get(KnowledgeBase, kb_id)
    if not kb or kb.org_id != org_id:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return kb


@router.get("", response_model=List[DocumentOut])
def list_documents(
    kb_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
    status: str = Query(default="all", pattern="^(queued|processing|ready|failed|deleting|all)$"),
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
) -> List[DocumentOut]:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.readable_kb_ids():
        raise PermissionDeniedError("No access to this knowledge base")

    query = select(Document).where(Document.kb_id == kb_id)
    if status != "all":
        query = query.where(Document.status == status)
    query = query.order_by(Document.created_at.desc()).limit(limit).offset(offset)

    docs = db.scalars(query).all()
    return [DocumentOut.model_validate(d) for d in docs]


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    kb_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> DocumentOut:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.granted_kb_ids("write"):
        raise PermissionDeniedError("No permission to upload to this knowledge base")

    # Validate file
    settings = get_settings()
    content = await file.read()
    if len(content) > settings.ingest_max_file_size_mb * 1024 * 1024:
        raise ValidationError(f"File too large (max {settings.ingest_max_file_size_mb} MB)")

    ext = file.filename.split(".")[-1].lower() if "." in file.filename else ""
    if ext not in settings.ingest_supported_formats:
        raise ValidationError(f"Unsupported format. Supported: {', '.join(settings.ingest_supported_formats)}")

    # Compute SHA256
    import hashlib
    sha256 = hashlib.sha256(content).hexdigest()

    # Check for duplicate
    existing = db.scalar(
        select(Document).where(Document.kb_id == kb_id, Document.sha256 == sha256)
    )
    if existing:
        raise ValidationError("Document with same content already exists in this KB")

    # Store in MinIO/S3
    from app.storage import store_object
    storage_key = f"{org_id}/{kb_id}/{sha256}"
    await store_object(storage_key, content, file.content_type)

    # Create document record
    doc = Document(
        kb_id=kb_id,
        title=file.filename,
        filename=file.filename,
        ext=ext,
        mime_type=file.content_type or "application/octet-stream",
        size_bytes=len(content),
        sha256=sha256,
        storage_key=storage_key,
        owner_id=current_user.id,
        status="queued",
        parser="auto",
        acl_mode="inherit",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # Enqueue ingestion job
    await enqueue_ingest_document(str(doc.id))

    return DocumentOut.model_validate(doc)


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(
    kb_id: UUID,
    doc_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> DocumentOut:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.readable_kb_ids():
        raise PermissionDeniedError("No access to this knowledge base")

    doc = db.get(Document, doc_id)
    if not doc or doc.kb_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")

    return DocumentOut.model_validate(doc)


@router.post("/{doc_id}/reprocess", response_model=DocumentOut)
def reprocess_document(
    kb_id: UUID,
    doc_id: UUID,
    request: DocumentReprocess,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> DocumentOut:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.granted_kb_ids("write"):
        raise PermissionDeniedError("No permission to reprocess documents in this KB")

    doc = db.get(Document, doc_id)
    if not doc or doc.kb_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.status in ("processing", "queued") and not request.force:
        raise ValidationError("Document already being processed")

    doc.status = "queued"
    doc.error = None
    doc.current_version += 1
    db.commit()

    # Re-enqueue
    import asyncio
    asyncio.create_task(enqueue_ingest_document(str(doc.id)))

    db.refresh(doc)
    return DocumentOut.model_validate(doc)


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    kb_id: UUID,
    doc_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> None:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.granted_kb_ids("manage"):
        raise PermissionDeniedError("No permission to delete documents in this KB")

    doc = db.get(Document, doc_id)
    if not doc or doc.kb_id != kb_id:
        raise HTTPException(status_code=404, detail="Document not found")

    doc.status = "deleting"
    db.commit()

    # TODO: Enqueue deletion job (remove chunks, embeddings, storage object)