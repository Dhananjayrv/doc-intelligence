"""Pydantic schemas for API requests/responses."""

from typing import Any, List, Optional
from uuid import UUID
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, HttpUrl
from typing import Literal


# --- Common ---

class HealthResponse(BaseModel):
    status: Literal["ok", "ready", "not_ready"]


class ErrorResponse(BaseModel):
    error: dict[str, Any]


# --- Auth ---

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10)
    full_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    org_id: Optional[UUID] = None
    transport: Literal["cookie", "body"] = "cookie"
    totp_token: str | None = None


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    org_id: Optional[UUID] = None


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordChangeRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=10)


class MFASetupResponse(BaseModel):
    secret: str
    qr_code_b64: str
    backup_codes: List[str]


class MFAVerifyRequest(BaseModel):
    secret: str
    token: str


# --- Organisations ---

class OrgOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    settings: dict = {}
    created_at: datetime

    class Config:
        from_attributes = True


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    status: str
    roles: List[str] = []
    joined_at: datetime

    class Config:
        from_attributes = True


class InviteRequest(BaseModel):
    email: EmailStr
    role_key: str = "member"
    team_id: Optional[UUID] = None
    workspace_id: Optional[UUID] = None


class InviteOut(BaseModel):
    id: UUID
    email: str
    role_key: str
    status: str
    expires_at: datetime
    created_at: datetime

    class Config:
        from_attributes = True


class MemberRoleUpdate(BaseModel):
    role_keys: List[str]


# --- Knowledge Bases ---

class KBBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    workspace_id: Optional[UUID] = None
    department_id: Optional[UUID] = None
    tags: List[str] = Field(default_factory=list)
    category: str = Field(default="", max_length=80)
    visibility: Literal["restricted", "workspace", "org"] = "restricted"
    embedding_config: dict = Field(default_factory=dict)
    chunking_config: dict = Field(default_factory=dict)
    retrieval_config: dict = Field(default_factory=dict)
    generation_config: dict = Field(default_factory=dict)


class KBCreate(KBBase):
    pass


class KBUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = None
    workspace_id: Optional[UUID] = None
    department_id: Optional[UUID] = None
    tags: Optional[List[str]] = None
    category: Optional[str] = None
    visibility: Optional[Literal["restricted", "workspace", "org"]] = None
    embedding_config: Optional[dict] = None
    chunking_config: Optional[dict] = None
    retrieval_config: Optional[dict] = None
    generation_config: Optional[dict] = None
    status: Optional[Literal["active", "archived"]] = None


class KBOut(BaseModel):
    id: UUID
    name: str
    description: str
    workspace_id: Optional[UUID]
    department_id: Optional[UUID]
    owner_id: Optional[UUID]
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
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class KBOptionsOut(BaseModel):
    embedding_models: List[str]
    chunking_strategies: List[str]
    rerankers: List[str]
    grounding_policies: List[str]


# --- Documents ---

class DocumentOut(BaseModel):
    id: UUID
    kb_id: UUID
    title: str
    filename: str
    ext: str
    mime_type: str
    size_bytes: int
    status: str
    parser: str
    page_count: Optional[int]
    char_count: int
    chunk_count: int
    token_count: int
    language: Optional[str]
    tags: List[str]
    source_type: str
    source_id: Optional[UUID]
    source_ref: Optional[str]
    source_url: Optional[str]
    acl_mode: str
    error: Optional[str]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentReprocess(BaseModel):
    force: bool = False


# --- Chat (RAG) ---

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    kb_ids: Optional[List[UUID]] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    provider_id: Optional[UUID] = None
    model: Optional[str] = None
    policy: Optional[Literal["strict", "lenient", "extractive"]] = None


class AskResponse(BaseModel):
    answer: str
    mode: str
    confidence: float
    grounded: bool
    citations: List[dict]
    follow_ups: List[str]
    unsupported_sentences: List[str]
    invalid_citations: List[str]
    usage: dict
    timings: dict


class StreamEvent(BaseModel):
    type: str
    stage: Optional[str] = None
    text: Optional[str] = None
    sources: Optional[List[dict]] = None
    retrieval_ms: Optional[float] = None
    trace: Optional[dict] = None
    knowledge_bases: Optional[List[dict]] = None
    model: Optional[str] = None
    provider: Optional[str] = None
    message_id: Optional[str] = None
    content: Optional[str] = None
    mode: Optional[str] = None
    confidence: Optional[float] = None
    grounded: Optional[bool] = None
    citations: Optional[List[dict]] = None
    follow_ups: Optional[List[str]] = None
    unsupported_sentences: Optional[List[str]] = None
    invalid_citations: Optional[List[str]] = None
    usage: Optional[dict] = None
    timings: Optional[dict] = None
    code: Optional[str] = None
    message: Optional[str] = None


class ConversationOut(BaseModel):
    id: UUID
    title: str
    kb_ids: List[UUID]
    team_id: Optional[UUID]
    archived: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=300)
    kb_ids: List[UUID] = Field(default_factory=list)
    team_id: Optional[UUID] = None


# --- Admin ---

class OrgAdminOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    user_count: int
    kb_count: int

    class Config:
        from_attributes = True


class UserAdminOut(BaseModel):
    id: UUID
    email: str
    full_name: str
    status: str
    is_platform_admin: bool
    last_login_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class ApiKeyAdminOut(BaseModel):
    id: UUID
    name: str
    prefix: str
    org_id: UUID
    scopes: List[str]
    created_by: UUID
    expires_at: Optional[datetime]
    revoked_at: Optional[datetime]
    last_used_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class AuditEventOut(BaseModel):
    id: int
    org_id: Optional[UUID]
    actor_email: Optional[str]
    action: str
    resource_type: Optional[str]
    resource_id: Optional[str]
    outcome: str
    ip: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class UsageStatsOut(BaseModel):
    total_questions: int
    total_tokens_in: int
    total_tokens_out: int
    total_cost_usd: float
    avg_latency_ms: float
    by_mode: dict
    by_provider: dict


# --- Knowledge Base Options ---

class KBOptionsOut(BaseModel):
    embedding_models: List[str]
    chunking_strategies: List[str]
    rerankers: List[str]
    grounding_policies: List[str]