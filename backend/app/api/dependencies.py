"""FastAPI dependencies for authentication, database, and org context."""

from typing import Annotated, Optional
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db as get_db_session
from app.models import User, Organization, Membership, UserSession
from app.utils.errors import AuthenticationError, PermissionDeniedError
from app.services.jwt import decode_token
from app.services.ratelimit import get_rate_limiter

# --- Database ---

def get_db() -> Session:
    """Get database session."""
    return next(get_db_session())


# --- Authentication ---

async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
    db: Session = Depends(get_db),
) -> "User":
    """Get current authenticated user from access token."""
    settings = get_settings()

    # Try cookie first (for browser)
    refresh_token = None
    if hasattr(Request, "_cookies"):
        refresh_token = Request._cookies.get("docintel_refresh")

    # Try Authorization header
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]

    if not token:
        raise AuthenticationError("Missing access token")

    try:
        payload = decode_token(token)
    except Exception as e:
        raise AuthenticationError(f"Invalid token: {e}")

    if payload.type != "access":
        raise AuthenticationError("Invalid token type")

    user_id = UUID(payload.sub)
    user = db.scalar(select(User).where(User.id == user_id, User.status == "active"))
    if not user:
        raise AuthenticationError("User not found or inactive")

    # Verify org access if X-Org-Id provided
    if x_org_id:
        org_id = UUID(x_org_id)
        membership = db.scalar(
            select(Membership).where(
                Membership.org_id == org_id,
                Membership.user_id == user_id,
                Membership.status == "active",
            )
        )
        if not membership:
            raise PermissionDeniedError("No access to this organisation")

    # Attach org_id to user for convenience
    user._current_org_id = x_org_id
    return user


def get_org_id(
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
    current_user: "User" = Depends(get_current_user),
) -> UUID:
    """Get organisation ID from header or user's first membership."""
    if x_org_id:
        return UUID(x_org_id)

    # Fall back to user's first active membership
    db = next(get_db_session())
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == current_user.id,
            Membership.status == "active",
        )
    )
    if not membership:
        raise HTTPException(status_code=400, detail="No active organisation membership")
    return membership.org_id


def get_optional_org_id(
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> Optional[UUID]:
    """Get optional organisation ID from header."""
    if x_org_id:
        return UUID(x_org_id)
    return None


# --- Rate Limiting ---

async def rate_limit_dependency(
    request: Request,
    limit: int = 60,
    window: float = 60.0,
) -> None:
    """Rate limit by IP."""
    client_ip = request.client.host if request.client else "unknown"
    limiter = get_rate_limiter("sliding_window")
    result = await limiter.check(f"ip:{client_ip}", limit, window)
    if not result.allowed:
        from app.utils.errors import RateLimitError
        raise RateLimitError(
            "Rate limit exceeded",
            details={"retry_after": int(result.reset_at)},
        )


# --- Organization Context & Permissions ---

from dataclasses import dataclass
from typing import Callable


@dataclass
class OrgContext:
    """Context for organization-scoped operations."""
    db: Session
    org_id: UUID
    current_user: "User"
    membership: "Membership"


def requires(permission: str) -> Callable:
    """Dependency that checks if current user has a specific permission in the org."""
    async def check_permission(
        db: Session = Depends(get_db),
        org_id: UUID = Depends(get_org_id),
        current_user: "User" = Depends(get_current_user),
    ) -> OrgContext:
        from app.models import Membership
        from app.utils.errors import PermissionDeniedError

        membership = db.scalar(
            select(Membership).where(
                Membership.org_id == org_id,
                Membership.user_id == current_user.id,
                Membership.status == "active",
            )
        )
        if not membership:
            raise PermissionDeniedError("No access to this organisation")

        # TODO: Check if membership has the required permission
        # For now, we just check membership exists
        return OrgContext(db=db, org_id=org_id, current_user=current_user, membership=membership)

    return check_permission