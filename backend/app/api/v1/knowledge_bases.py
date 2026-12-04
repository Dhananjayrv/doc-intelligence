"""Knowledge base endpoints: CRUD, access control, options."""

from typing import Annotated, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user, get_org_id
from app.models import KnowledgeBase, Role, RolePermission, RoleAssignment
from app.rbac.authorizer import Authorizer, Principal
from app.utils.errors import PermissionDeniedError, ValidationError

router = APIRouter()


# --- Schemas ---

class KBBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    workspace_id: UUID | None = None
    department_id: UUID | None = None
    tags: List[str] = Field(default_factory=list)
    category: str = Field(default="", max_length=80)
    visibility: str = Field(default="restricted", pattern="^(restricted|workspace|org)$")
    embedding_config: dict = Field(default_factory=dict)
    chunking_config: dict = Field(default_factory=dict)
    retrieval_config: dict = Field(default_factory=dict)
    generation_config: dict = Field(default_factory=dict)


class KBCreate(KBBase):
    pass


class KBUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    workspace_id: UUID | None = None
    department_id: UUID | None = None
    tags: List[str] | None = None
    category: str | None = None
    visibility: str | None = Field(default=None, pattern="^(restricted|workspace|org)$")
    embedding_config: dict | None = None
    chunking_config: dict | None = None
    retrieval_config: dict | None = None
    generation_config: dict | None = None
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class KBOut(BaseModel):
    id: str
    name: str
    description: str
    workspace_id: str | None
    department_id: str | None
    owner_id: str | None
    tags: List[str]
    category: str
    visibility: str
    embedding_config: dict
    chunking_config: dict
    retrieval_config: dict
    generation_config: dict
    status: str
    config_version: int
    is_sample: bool
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class KBOptionsOut(BaseModel):
    embedding_models: List[str]
    chunking_strategies: List[str]
    rerankers: List[str]
    grounding_policies: List[str]


# --- Routes ---

router = APIRouter()


def _get_kb_or_404(db: Session, org_id: UUID, kb_id: UUID) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if not kb or kb.org_id != org_id:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return kb


@router.get("", response_model=List[KBOut])
def list_kbs(
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
    status: str = Query(default="active", pattern="^(active|archived|all)$"),
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
) -> List[KBOut]:
    authorizer = Authorizer(db, Principal.from_user(get_current_user(), str(org_id)))
    scope = authorizer.access_scope()

    query = select(KnowledgeBase).where(KnowledgeBase.org_id == org_id)
    if status != "all":
        query = query.where(KnowledgeBase.status == status)
    if scope.kb_levels:
        query = query.where(KnowledgeBase.id.in_(scope.readable_kb_ids()))

    kbs = db.scalars(query.limit(limit).offset(offset)).all()
    return [KBOut.model_validate(k) for k in kbs]


@router.post("", response_model=KBOut, status_code=status.HTTP_201_CREATED)
def create_kb(
    request: KBCreate,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> KBOut:
    authorizer = Authorizer(db, Principal.from_user(current_user, str(org_id)))
    authorizer.require("kb.create")

    kb = KnowledgeBase(
        org_id=org_id,
        owner_id=current_user.id,
        **request.model_dump(),
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)

    # Grant owner manage privilege
    from app.models import ResourceGrant
    grant = ResourceGrant(
        org_id=org_id,
        resource_type="knowledge_base",
        resource_id=kb.id,
        subject_type="user",
        subject_id=current_user.id,
        privilege="manage",
        effect="allow",
        created_by=current_user.id,
    )
    db.add(grant)
    db.commit()

    return KBOut.model_validate(kb)


@router.get("/{kb_id}", response_model=KBOut)
def get_kb(
    kb_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> KBOut:
    authorizer = Authorizer(db, Principal.from_user(current_user, str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.readable_kb_ids():
        raise PermissionDeniedError("No access to this knowledge base")

    return KBOut.model_validate(kb)


@router.patch("/{kb_id}", response_model=KBOut)
def update_kb(
    kb_id: UUID,
    request: KBUpdate,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> KBOut:
    authorizer = Authorizer(db, Principal.from_user(current_user, str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.granted_kb_ids("manage"):
        raise PermissionDeniedError("No permission to update this knowledge base")

    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(kb, field, value)

    kb.config_version += 1
    db.commit()
    db.refresh(kb)
    return KBOut.model_validate(kb)


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_kb(
    kb_id: UUID,
    org_id: Annotated[UUID, Depends(get_org_id)],
    db: Session = Depends(get_db),
    current_user: Annotated["User", Depends(get_current_user)],
) -> None:
    authorizer = Authorizer(db, Principal.from_user(current_user, str(org_id)))
    scope = authorizer.access_scope()
    kb = _get_kb_or_404(db, org_id, kb_id)

    if kb.id not in scope.granted_kb_ids("manage"):
        raise PermissionDeniedError("No permission to delete this knowledge base")

    kb.status = "archived"
    db.commit()


@router.get("/options", response_model=KBOptionsOut)
def get_kb_options() -> KBOptionsOut:
    return KBOptionsOut(
        embedding_models=[
            "sentence-transformers/all-MiniLM-L6-v2",
            "sentence-transformers/all-mpnet-base-v2",
            "text-embedding-3-small",
            "text-embedding-3-large",
            "cohere-embed-v3",
        ],
        chunking_strategies=[
            "recursive",
            "semantic",
            "markdown",
            "code",
            "table",
            "parent_child",
        ],
        rerankers=["lexical", "cohere", "cross_encoder", "none"],
        grounding_policies=["strict", "lenient", "extractive"],
    )