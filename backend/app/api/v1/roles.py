"""Permission catalogue, roles, role assignments and resource grants."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import OrgContext, get_org_context, requires
from app.api.schemas import ORM, Ok
from app.models import (
    Document,
    KnowledgeBase,
    ResourceGrant,
    Role,
    RoleAssignment,
)
from app.rbac.authorizer import MANAGE
from app.rbac.catalog import PERMISSIONS
from app.services import org_service
from app.utils.errors import NotFound, PermissionDenied, ValidationError

router = APIRouter(tags=["access control"])


@router.get("/permissions")
def permission_catalog(ctx: OrgContext = Depends(get_org_context)) -> list[dict[str, str]]:
    return [{"key": k, "category": c, "description": d} for k, (c, d) in PERMISSIONS.items()]


@router.get("/me/permissions")
def my_permissions(ctx: OrgContext = Depends(get_org_context)) -> dict[str, Any]:
    return ctx.authz.effective_permissions()


class RoleOut(ORM):
    id: uuid.UUID
    key: str
    name: str
    description: str
    is_system: bool
    rank: int
    permissions: list[str] = []
    assignment_count: int = 0


@router.get("/roles", response_model=list[RoleOut])
def list_roles(ctx: OrgContext = Depends(requires("org.view"))) -> list[RoleOut]:
    roles = list(ctx.db.scalars(select(Role).where(Role.org_id == ctx.org_id).order_by(Role.rank.desc(), Role.name)))
    perms = org_service.role_permissions(ctx.db, [r.id for r in roles])
    counts = dict(ctx.db.execute(select(RoleAssignment.role_id, func.count()).where(RoleAssignment.org_id == ctx.org_id).group_by(RoleAssignment.role_id)).all())
    out = []
    for r in roles:
        item = RoleOut.model_validate(r)
        item.permissions = sorted(perms.get(r.id, []))
        item.assignment_count = counts.get(r.id, 0)
        out.append(item)
    return out


class RoleIn(BaseModel):
    key: str = Field(default="", max_length=64)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    permissions: list[str]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(body: RoleIn, ctx: OrgContext = Depends(requires("admin.roles"))) -> RoleOut:
    role = org_service.create_custom_role(ctx.db, ctx.authz, key=body.key, name=body.name, description=body.description, permissions=body.permissions)
    ctx.db.commit()
    item = RoleOut.model_validate(role)
    item.permissions = sorted(body.permissions)
    return item


class RoleUpdateIn(BaseModel):
    name: str | None = None
    description: str | None = None
    permissions: list[str] | None = None


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: uuid.UUID, body: RoleUpdateIn, ctx: OrgContext = Depends(requires("admin.roles"))) -> RoleOut:
    role = org_service.get_role(ctx.db, ctx.org_id, role_id)
    org_service.update_custom_role(ctx.db, ctx.authz, role, name=body.name, description=body.description, permissions=body.permissions)
    ctx.db.commit()
    item = RoleOut.model_validate(role)
    item.permissions = sorted(org_service.role_permissions(ctx.db, [role.id])[role.id])
    return item


@router.delete("/roles/{role_id}", response_model=Ok)
def delete_role(role_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.roles"))) -> Ok:
    role = org_service.get_role(ctx.db, ctx.org_id, role_id)
    if role.is_system:
        raise ValidationError("System roles cannot be deleted.")
    ctx.db.delete(role)
    ctx.db.commit()
    return Ok()


# ------------------------------------------------------------------------ role assignments


class AssignmentIn(BaseModel):
    role_id: uuid.UUID
    user_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    scope_type: str = Field(default="org", pattern="^(org|workspace)$")
    scope_id: uuid.UUID | None = None
    expires_at: datetime | None = None


class AssignmentOut(ORM):
    id: uuid.UUID
    role_id: uuid.UUID
    role_key: str
    user_id: uuid.UUID | None
    team_id: uuid.UUID | None
    scope_type: str
    scope_id: uuid.UUID | None
    expires_at: datetime | None
    granted_by: uuid.UUID | None
    created_at: datetime


@router.get("/role-assignments", response_model=list[AssignmentOut])
def list_assignments(ctx: OrgContext = Depends(requires("org.view"))) -> list[AssignmentOut]:
    from app.models import RoleAssignment, Role, User, Team
    rows = ctx.db.execute(
        select(RoleAssignment, Role, User, Team)
        .join(Role, RoleAssignment.role_id == Role.id)
        .join(User, RoleAssignment.user_id == User.id, isouter=True)
        .join(Team, RoleAssignment.team_id == Team.id, isouter=True)
        .where(RoleAssignment.org_id == ctx.org_id)
    ).all()
    out = []
    for a, role, user, team in rows:
        out = AssignmentOut.model_validate(a)
        out.role_key = role.key
        out.user_id = user.id if user else None
        out.team_id = team.id if team else None
        out.granted_by = a.granted_by
        out.created_at = a.created_at
        out.append(out)
    return out


@router.post("/role-assignments", response_model=AssignmentOut, status_code=201)
def create_assignment(body: AssignmentIn, ctx: OrgContext = Depends(requires("admin.roles"))) -> AssignmentOut:
    role = ctx.db.get(Role, body.role_id)
    if role is None or role.org_id != ctx.org_id:
        raise NotFound("Role not found.")
    if body.user_id is not None:
        user = ctx.db.get(User, body.user_id)
        if user is None or user.id != body.user_id:
            raise ValidationError("User not found.")
    if body.team_id is not None:
        team = ctx.db.get(Team, body.team_id)
        if team is None or team.org_id != ctx.org_id:
            raise ValidationError("Team not found.")
    if body.scope_type == "workspace" and body.scope_id is not None:
        ws = ctx.db.get(Workspace, body.scope_id)
        if ws is None or ws.org_id != ctx.org_id:
            raise ValidationError("Workspace not found.")
    elif body.scope_type != "org":
        raise ValidationError("scope_type must be org or workspace.")
    if body.scope_type == "org" and body.scope_id is not None:
        raise ValidationError("scope_id must be null for org scope.")
    assignment = RoleAssignment(org_id=ctx.org_id, role_id=body.role_id, user_id=body.user_id, team_id=body.team_id, scope_type=body.scope_type, scope_id=body.scope_id, expires_at=body.expires_at, granted_by=ctx.user_id)
    ctx.db.add(assignment)
    ctx.db.commit()
    return AssignmentOut.model_validate(assignment)


@router.delete("/role-assignments/{assignment_id}", response_model=Ok)
def delete_assignment(assignment_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.roles"))) -> Ok:
    assignment = ctx.db.get(RoleAssignment, assignment_id)
    if assignment is None or assignment.org_id != ctx.org_id:
        raise NotFound("Assignment not found.")
    ctx.db.delete(assignment)
    ctx.db.commit()
    return Ok()


# ------------------------------------------------------------------------ resource grants


class GrantIn(BaseModel):
    resource_type: str = Field(pattern="^(knowledge_base|document)$")
    resource_id: uuid.UUID
    subject_type: str = Field(pattern="^(user|team|department|role|workspace|org)$")
    subject_id: uuid.UUID | None = None
    privilege: str = Field(pattern="^(read|write|manage)$")
    effect: str = Field(default="allow", pattern="^(allow|deny)$")
    expires_at: datetime | None = None
    constraints: dict[str, Any] = Field(default_factory=dict)
    note: str = ""


class GrantOut(ORM):
    id: uuid.UUID
    resource_type: str
    resource_id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID | None
    privilege: str
    effect: str
    expires_at: datetime | None
    constraints: dict[str, Any]
    note: str
    created_by: uuid.UUID | None
    created_at: datetime


@router.get("/grants", response_model=list[GrantOut])
def list_grants(resource_type: str | None = None, resource_id: uuid.UUID | None = None, ctx: OrgContext = Depends(requires("org.view"))) -> list[GrantOut]:
    query = select(ResourceGrant).where(ResourceGrant.org_id == ctx.org_id)
    if resource_type:
        query = query.where(ResourceGrant.resource_type == resource_type)
    if resource_id:
        query = query.where(ResourceGrant.resource_id == resource_id)
    return [GrantOut.model_validate(g) for g in ctx.db.scalars(query).all()]


@router.post("/grants", response_model=GrantOut, status_code=201)
def create_grant(body: GrantIn, ctx: OrgContext = Depends(requires("admin.roles"))) -> GrantOut:
    if body.resource_type == "knowledge_base":
        kb = ctx.db.get(KnowledgeBase, body.resource_id)
        if kb is None or kb.org_id != ctx.org_id:
            raise ValidationError("Knowledge base not found.")
    elif body.resource_type == "document":
        doc = ctx.db.get(Document, body.resource_id)
        if doc is None or doc.org_id != ctx.org_id:
            raise ValidationError("Document not found.")
    else:
        raise ValidationError("resource_type must be knowledge_base or document.")
    grant = ResourceGrant(org_id=ctx.org_id, **body.model_dump())
    ctx.db.add(grant)
    ctx.db.commit()
    return GrantOut.model_validate(grant)


@router.delete("/grants/{grant_id}", response_model=Ok)
def delete_grant(grant_id: uuid.UUID, ctx: OrgContext = Depends(requires("admin.roles"))) -> Ok:
    grant = ctx.db.get(ResourceGrant, grant_id)
    if grant is None or grant.org_id != ctx.org_id:
        raise NotFound("Grant not found.")
    ctx.db.delete(grant)
    ctx.db.commit()
    return Ok()